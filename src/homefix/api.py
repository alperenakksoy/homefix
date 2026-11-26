"""Retrieval API for the n8n agent's tools.

    uvicorn homefix.api:app --host 0.0.0.0 --port 8000

GET  /pages/<manual_id>/page_0031.png   rendered manual page
POST /search {"query": "...", "collection": "manuals"|"forum", "error_code": "E18",
              "brand": "Bosch", "appliance_type": "washer", "k": 5}

Ranking: BM25-style sparse search (Qdrant applies IDF), with an exact
error-code match boosted to the top. With TEXT_EMBEDDER=hashing the dense
vector is a fake (not semantic), so we use sparse only; with bge-m3 we fuse
dense + sparse (RRF).
"""
from __future__ import annotations

from typing import List, Optional

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from qdrant_client import QdrantClient, models

from homefix.config import get_settings
from homefix.ingestion.chunker import find_error_codes
from homefix.ingestion.embedders import build_text_embedder, sparse_encode
from homefix.vectorstore.collections import V_SPARSE, V_TEXT

s = get_settings()
client = QdrantClient(url=s.qdrant_url, api_key=s.qdrant_api_key or None)
embedder = build_text_embedder(s.text_embedder, s.text_dim)
app = FastAPI(title="HomeFix retrieval")
# Rendered manual pages (data/pages/<manual_id>/page_0031.png) for the evidence panel.
(s.data_dir / "pages").mkdir(parents=True, exist_ok=True)
app.mount("/pages", StaticFiles(directory=s.data_dir / "pages"), name="pages")

NONE_VALUES = {"", "none", "null", "n/a", "unknown"}
STOPWORDS = {"the", "a", "an", "and", "or", "is", "are", "my", "it", "its", "of", "to", "in", "on", "with",
             "not", "no", "does", "doesn't", "won't", "wont", "there", "still", "shows", "showing", "display",
             "error", "code", "problem", "appliance", "machine"}


class SearchRequest(BaseModel):
    query: str
    collection: str = "manuals"          # manuals | forum
    error_code: Optional[str] = None
    brand: Optional[str] = None
    appliance_type: Optional[str] = None
    k: int = 5
    compact: bool = False      # True for the LLM tools: short text, only useful fields (saves tokens)


def _clean(v: Optional[str]) -> Optional[str]:
    return None if v is None or v.strip().lower() in NONE_VALUES else v.strip()


def _query(coll: str, text: str, must: List[models.Condition], must_not: List[models.Condition], k: int):
    flt = models.Filter(must=must or None, must_not=must_not or None)
    idx, val = sparse_encode(text)
    sparse = models.SparseVector(indices=idx, values=val)
    if s.text_embedder == "hashing":
        return client.query_points(coll, query=sparse, using=V_SPARSE, query_filter=flt,
                                   limit=k, with_payload=True).points
    dense = embedder.embed([text])[0]
    return client.query_points(
        coll, prefetch=[models.Prefetch(query=dense, using=V_TEXT, filter=flt, limit=k * 4),
                        models.Prefetch(query=sparse, using=V_SPARSE, filter=flt, limit=k * 4)],
        query=models.FusionQuery(fusion=models.Fusion.RRF), limit=k, with_payload=True).points


def _brand(brand: str) -> models.FieldCondition:
    """Keyword match is case-sensitive: accept "BOSCH", "bosch", "Bosch", "LG"."""
    variants = list({brand, brand.lower(), brand.upper(), brand.title(), brand.capitalize()})
    return models.FieldCondition(key="brand", match=models.MatchAny(any=variants))


def _eq(key: str, value: str) -> models.FieldCondition:
    return models.FieldCondition(key=key, match=models.MatchValue(value=value))


@app.get("/health")
def health() -> dict:
    return {"ok": True}


@app.post("/search")
def search(req: SearchRequest) -> dict:
    coll = s.manuals_collection if req.collection == "manuals" else s.forum_collection
    code = _clean(req.error_code)
    # canonical form ("E:18" -> "E18"), the same as at ingestion time
    codes = (find_error_codes(code) or [code.replace(':', '').replace('-', '')]) if code else find_error_codes(req.query)
    appliance = _clean(req.appliance_type)
    brand = _clean(req.brand)
    # Brand / appliance are already filters; as query words they just add noise.
    drop = STOPWORDS | {w.lower() for w in [brand or "", appliance or ""] for w in w.split()}
    words = [w for w in req.query.split() if w.lower().strip(".,!?") not in drop]
    text = " ".join([*words, *codes]) or req.query
    must_not = [_eq("kind", "page")] if coll == s.manuals_collection else []

    # Try the most specific filter first, then relax it if nothing matches
    # (e.g. user has a Bosch washer but we only have a Midea washer manual).
    filter_levels = [
        [c for c in [appliance and _eq("appliance_type", appliance.lower()), brand and _brand(brand)] if c],
        [c for c in [appliance and _eq("appliance_type", appliance.lower())] if c],
        [],
    ]
    hits, relaxed = [], 0
    for level, must in enumerate(filter_levels):
        found = []
        for c in codes:  # exact error-code matches first
            found += _query(coll, text, must + [_eq("error_codes", c)], must_not, req.k)
        found += _query(coll, text, must, must_not, req.k)
        seen, hits = set(), []
        for h in found:
            if h.id not in seen:
                seen.add(h.id)
                hits.append(h)
        if hits:
            relaxed = level
            break

    keep = {"manual_id", "brand", "model", "page_no", "section_path", "kind", "text",       # manuals
            "post_id", "source", "url", "title", "body", "accepted_answer", "resolved", "score"}  # forum
    out = []
    for h in hits[: req.k]:
        p = dict(h.payload or {})
        p.pop("bbox", None)
        exact = bool(set(codes) & set(p.get("error_codes") or []))
        if req.compact:   # every token here is re-sent to the LLM on each agent step
            p = {k: v for k, v in p.items() if k in keep and v not in (None, "", [])}
            for f in ("text", "body", "accepted_answer"):
                if isinstance(p.get(f), str) and len(p[f]) > 500:
                    p[f] = p[f][:500] + "…"
            if "section_path" in p:
                p["section_path"] = " > ".join(p["section_path"][-2:])
        else:
            p["score"] = round(float(h.score), 4)
        p["exact_code_match"] = exact
        out.append(p)
    return {"results": out, "filters_relaxed": relaxed > 0, "codes": codes}


# --------------------------------------------------------------------------- #
# Categories + manuals (the page's step 1)
# --------------------------------------------------------------------------- #
import json
import re
import shutil

from fastapi import File, Form, HTTPException, UploadFile

from homefix.ingestion.embedders import build_page_embedder
from homefix.ingestion.pipeline import ingest_pdf
from homefix.schemas import ManualMeta

# id = the appliance_type stored on every manual chunk
BUILTIN = [
    {"id": "washer", "label": "Washing machine", "icon": "🧺"},
    {"id": "tv", "label": "TV", "icon": "📺"},
    {"id": "dishwasher", "label": "Dishwasher", "icon": "🍽️"},
    {"id": "dryer", "label": "Dryer", "icon": "🌀"},
    {"id": "fridge", "label": "Fridge", "icon": "🧊"},
]
CUSTOM_FILE = s.data_dir / "categories.json"      # user-created categories
UPLOAD_DIR = s.data_dir / "manuals" / "uploads"


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40]


def _custom() -> list:
    return json.loads(CUSTOM_FILE.read_text()) if CUSTOM_FILE.exists() else []


def _all_manuals() -> list:
    """Group chunk payloads by manual_id -> Manual (frontend/src/api/types.ts)."""
    by_id, offset = {}, None
    while True:
        pts, offset = client.scroll(s.manuals_collection, limit=1000, offset=offset, with_vectors=False,
                                    with_payload=["manual_id", "brand", "model", "appliance_type", "page_no"])
        for p in pts:
            d = p.payload or {}
            m = by_id.setdefault(d.get("manual_id"), {
                "id": d.get("manual_id"), "name": " ".join(filter(None, [d.get("brand"), d.get("model")])),
                "brand": d.get("brand") or "", "appliance_type": d.get("appliance_type") or "", "pages": 0})
            m["pages"] = max(m["pages"], d.get("page_no") or 0)
        if offset is None:
            break
    return sorted(by_id.values(), key=lambda m: m["name"])


@app.get("/manuals")
def list_manuals(category: Optional[str] = None) -> list:
    ms = _all_manuals()
    return [m for m in ms if not category or m["appliance_type"] == category]


@app.get("/categories")
def list_categories() -> list:
    counts = {}
    for m in _all_manuals():
        counts[m["appliance_type"]] = counts.get(m["appliance_type"], 0) + 1
    cats = [dict(c, builtin=True) for c in BUILTIN]
    known = {c["id"] for c in cats}
    for c in _custom():
        if c["id"] not in known:
            cats.append(dict(c, builtin=False)); known.add(c["id"])
    for t in counts:                       # types that exist in the data but nowhere else
        if t and t not in known:
            cats.append({"id": t, "label": t.replace("-", " ").title(), "icon": "🔧", "builtin": False})
    for c in cats:
        c["manuals"] = counts.get(c["id"], 0)
    return cats


@app.post("/manuals")
def upload_manual(file: UploadFile = File(...), brand: str = Form(""), model: str = Form(""),
                  category: str = Form(""), new_category: str = Form("")) -> dict:
    """Upload a PDF manual into an existing category, or create a new category with it."""
    if not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(400, "Please upload a PDF file.")
    if new_category.strip():
        cat = {"id": _slug(new_category), "label": new_category.strip()[:40], "icon": "🔧"}
        if not cat["id"]:
            raise HTTPException(400, "Category name needs letters or numbers.")
        custom = _custom()
        if cat["id"] not in {c["id"] for c in BUILTIN + custom}:
            CUSTOM_FILE.parent.mkdir(parents=True, exist_ok=True)
            CUSTOM_FILE.write_text(json.dumps(custom + [cat], indent=2))
        category = cat["id"]
    if not category:
        raise HTTPException(400, "Choose a category or name a new one.")

    brand = brand.strip() or "Unknown"
    model = model.strip() or (file.filename or "manual")[:-4]
    manual_id = _slug(f"{brand}-{model}") or "manual"
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    pdf = UPLOAD_DIR / f"{manual_id}.pdf"
    with open(pdf, "wb") as f:
        shutil.copyfileobj(file.file, f)
    if pdf.read_bytes()[:5] != b"%PDF-":
        pdf.unlink()
        raise HTTPException(400, "That file is not a valid PDF.")

    meta = ManualMeta(manual_id=manual_id, brand=brand, model=model, appliance_type=category, source_file=pdf.name)
    try:
        r = ingest_pdf(pdf, meta, client, s, embedder, build_page_embedder(s.page_embedder))
    except Exception as e:
        raise HTTPException(500, f"Could not read this PDF: {e}")
    if r["chunks"] == 0:
        raise HTTPException(400, "No text found in this PDF (is it a scan?). Try another file.")
    try:   # also make its pages findable by image search (needs the "vision" extra)
        from homefix.ingestion.pipeline import english_pages
        from homefix.vision import index_pages
        index_pages(client, s, manual_id, brand, model, category, english_pages(pdf))
    except Exception as e:  # text search still works without it
        print("page-image indexing skipped:", e)
    return {"id": manual_id, "name": f"{brand} {model}", "brand": brand, "appliance_type": category,
            "pages": r["pages"], "chunks": r["chunks"], "error_codes": r["error_codes"][:20]}


# --------------------------------------------------------------------------- #
# Image retrieval (CLIP): photo -> similar manual pages, text -> diagram pages
# --------------------------------------------------------------------------- #
class ImageSearchRequest(BaseModel):
    image_b64: Optional[str] = None     # the user's photo (base64 or data: URL)
    query: Optional[str] = None         # text, e.g. "drain pump filter diagram"
    appliance_type: Optional[str] = None
    k: int = 4
    include_top_image: bool = False     # also return the best page as a small JPEG (for the vision model)


@app.post("/search_images")
def search_images(req: ImageSearchRequest) -> dict:
    from homefix import vision
    appliance = _clean(req.appliance_type)
    runs = []
    if req.image_b64:
        runs.append(vision.search_pages(client, s, vision.embed_images([vision.decode_image(req.image_b64)])[0], appliance, req.k * 2))
    if _clean(req.query):
        runs.append(vision.search_pages(client, s, vision.embed_text(req.query), appliance, req.k * 2))
    if not runs:
        raise HTTPException(400, "Send image_b64 and/or query.")
    # Reciprocal Rank Fusion when we have both a photo and a text query
    fused = {}
    for run in runs:
        for rank, h in enumerate(run):
            e = fused.setdefault(h.id, {"hit": h, "rrf": 0.0, "sim": 0.0})
            e["rrf"] += 1.0 / (60 + rank)
            e["sim"] = max(e["sim"], float(h.score))
    best = sorted(fused.values(), key=lambda e: -e["rrf"])[: req.k]
    results = [{
        "manual_id": e["hit"].payload["manual_id"], "brand": e["hit"].payload.get("brand"),
        "model": e["hit"].payload.get("model"), "page_no": e["hit"].payload["page_no"],
        "similarity": round(e["sim"], 3),
        "page_image_url": f"/pages/{e['hit'].payload['manual_id']}/page_{e['hit'].payload['page_no']:04d}.png",
    } for e in best]
    out = {"results": results}
    if req.include_top_image and best:
        out["top_page_b64"] = vision.page_jpeg_b64(best[0]["hit"].payload["image_path"])
    return out


# --------------------------------------------------------------------------- #
# History + memory (per anonymous browser user_id)
# --------------------------------------------------------------------------- #
from homefix.memory import Store

store = Store(s.data_dir / "homefix.db")


class HistoryIn(BaseModel):
    user_id: str
    question: str
    response: dict
    category: Optional[str] = None
    had_photo: bool = False
    follow_up_of: Optional[str] = None


class ApplianceIn(BaseModel):
    user_id: str
    category: str
    brand: str = ""
    model: str = ""
    nickname: str = ""
    notes: str = ""


def _uid(user_id: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{8,64}", user_id or ""):
        raise HTTPException(400, "Missing or invalid user_id.")
    return user_id


@app.get("/history")
def history_list(user_id: str) -> list:
    return store.list_history(_uid(user_id))


@app.get("/history/{hid}")
def history_get(hid: str, user_id: str) -> dict:
    h = store.get_history(_uid(user_id), hid)
    if not h:
        raise HTTPException(404, "Not found.")
    return h


@app.post("/history")
def history_add(h: HistoryIn) -> dict:
    return {"id": store.add_history(_uid(h.user_id), h.question, h.response, h.category, h.had_photo, h.follow_up_of)}


@app.delete("/history/{hid}")
def history_delete(hid: str, user_id: str) -> dict:
    return {"deleted": store.delete_history(_uid(user_id), hid)}


@app.delete("/history")
def history_clear(user_id: str) -> dict:
    return {"deleted": store.delete_history(_uid(user_id))}


@app.get("/memory")
def memory_list(user_id: str, category: Optional[str] = None) -> list:
    return store.list_appliances(_uid(user_id), category)


@app.get("/memory/context")
def memory_context(user_id: str, category: Optional[str] = None) -> dict:
    return {"context": store.context(_uid(user_id), category)}


@app.post("/memory")
def memory_add(a: ApplianceIn) -> dict:
    return {"id": store.save_appliance(_uid(a.user_id), a.category, a.brand, a.model, a.nickname, a.notes)}


@app.put("/memory/{aid}")
def memory_update(aid: str, a: ApplianceIn) -> dict:
    return {"id": store.save_appliance(_uid(a.user_id), a.category, a.brand, a.model, a.nickname, a.notes, aid=aid)}


@app.delete("/memory/{aid}")
def memory_delete(aid: str, user_id: str) -> dict:
    return {"deleted": store.delete_appliance(_uid(user_id), aid)}
