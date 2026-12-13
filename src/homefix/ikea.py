"""IKEA assembly instructions, fetched on request by article number.

People throw the paper manual away, then move house and can't rebuild the wardrobe. Every IKEA
product has an article number on a sticker on the furniture (e.g. 002.638.50). From it:

    article number -> https://www.ikea.com/<market>/p/<digits>/      (the official product page)
                   -> the "assembly_instructions/*.pdf" links on that page
                   -> PDF pages rendered to PNG and indexed with CLIP (manual_pages collection)

Why this is a MULTIMODAL retrieval problem: IKEA instructions are wordless drawings. The step pages
of the BILLY manual contain 2-32 characters of text each (page number, document id), so text search
finds nothing; the only way to find "where am I" is to compare a photo with the drawings (CLIP).

Being a good citizen: one product page + its PDFs per user request, cached on disk after that, an
honest User-Agent, and never IKEA's search pages (robots.txt disallows them; we only use /p/ pages
and the PDFs they link). The PDFs are IKEA's copyright: they stay on this machine, they are not
redistributed or committed (data/ is gitignored).
"""
from __future__ import annotations

import html
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import List, Optional

MARKET = os.environ.get("IKEA_MARKET", "de/en")          # country/language of ikea.com
# Some products are only sold in some countries: if MARKET has no page, try these (English) sites too.
FALLBACK_MARKETS = [m for m in ("gb/en", "us/en", "nl/en", "se/en") if m != MARKET]
UA = "HomeFix/0.1 (university student project; fetches one product page and its assembly PDF on request)"
MAX_PDF_BYTES = 40 * 1024 * 1024
SAFETY_TEXT_CHARS = 500      # text-heavy pages are warnings in many languages, not steps
SAFETY_TEXT_MIN = 150        # ... or text with little drawing: one language's warning (FAXÄLVEN p.5: 722 chars,
TEXT_PAGE_INK = 0.012        # 0.9% ink) vs a step with a note (SILVERGLANS p.28: 264 chars, 1.7% ink)
BLANK_INK = 0.001            # < 0.1% dark pixels = blank (end of the booklet); thin wall-anchoring
                             # drawings measure ~0.3%, truly blank pages 0.00-0.01%

# "002.638.50", "00263850", "S299.321.81", "s29932181", or a product URL ending in "-00263850/"
_ART = re.compile(r"(?i)(?<![\d])(s)?\s?(\d{3})[.\s-]?(\d{3})[.\s-]?(\d{2})(?![\d])")


class IkeaError(Exception):
    pass


def parse_article(text: str) -> Optional[str]:
    """Normalise to IKEA's URL form: 8 digits, prefixed with 's' for combinations."""
    m = _ART.search(text or "")
    if not m:
        return None
    return ("s" if m.group(1) else "") + m.group(2) + m.group(3) + m.group(4)


# Direct links to IKEA documents (allowed by ikea.com's robots.txt, unlike web-api.ikea.com):
# https://www.ikea.com/de/en/assembly_instructions/malm-chest-of-4-drawers-white__AA-1972340-2-2.pdf
_PDF = re.compile(r"https?://www\.ikea\.com/[a-z]{2}/[a-z]{2}/(assembly_instructions|manuals)/([a-z0-9-]+)__(AA-\d+)[^\s\"'<>]*?\.pdf", re.I)


def parse_ref(text: str) -> Optional[dict]:
    """What the user pasted: IKEA instruction PDF link(s), a product link or an article number."""
    text = text or ""
    if "second-hand" in text or "buy-from-ikea" in text:
        raise IkeaError("That is a listing in IKEA's second-hand marketplace. HomeFix can't read those pages "
                        "(IKEA doesn't allow automated access to them). On the listing, open \"Assembly instructions\", "
                        "copy that PDF link and paste it here (you can paste several links at once).")
    if re.fullmatch(r"(?i)\s*aa-\d+\s*", text):              # a product saved from PDF links, reopened
        return {"key": text.strip().lower()}
    pdfs = [m.group(0) for m in _PDF.finditer(text)]
    if pdfs:
        rest = _PDF.sub(" ", text)                        # an article number typed next to the links
        return {"key": _PDF.search(pdfs[0]).group(3).lower(), "pdfs": pdfs, "alias": parse_article(rest)}
    art = parse_article(text)
    return {"key": art} if art else None


def _aliases_file(s) -> Path:
    return s.data_dir / "ikea" / "aliases.json"


def remember_alias(s, article: str, key: str) -> None:
    """Article number -> a product known only from its PDF links (e.g. discontinued MALM 304.035.71)."""
    f = _aliases_file(s)
    f.parent.mkdir(parents=True, exist_ok=True)
    data = json.loads(f.read_text()) if f.exists() else {}
    data[article] = key
    f.write_text(json.dumps(data, indent=1))


def alias(s, article: str) -> Optional[str]:
    f = _aliases_file(s)
    return json.loads(f.read_text()).get(article) if f.exists() else None


def product_from_pdfs(urls: List[str]) -> dict:
    """A 'product' built from document links alone (no product page to read: e.g. discontinued items)."""
    docs, slug = [], None
    for u in dict.fromkeys(urls):
        m = _PDF.search(u)
        group = "assembly" if m.group(1).lower() == "assembly_instructions" else "manual"
        docs.append({"group": group, "header": DOC_HEADERS[group], "label": "", "url": u})
        slug = slug or m.group(2)
    words = (slug or "ikea-product").split("-")
    title = " ".join([words[0].upper()] + words[1:])
    key = _PDF.search(urls[0]).group(3)
    return {"article": key.lower(), "article_display": key.upper(), "title": title, "image": None, "url": urls[0],
            "description": "", "documents": docs, "pdfs": [d["url"] for d in docs if d["group"] == "assembly"],
            "videos": [], "good_to_know": [], "materials": [], "care": [], "safety": [], "packages": []}


def display(article: str) -> str:
    if article.lower().startswith("aa-"):                     # keyed by an instruction document id
        return article.upper()
    d = article.lstrip("sS")
    return ("S" if article[:1].lower() == "s" else "") + f"{d[:3]}.{d[3:6]}.{d[6:]}"


def _get(url: str, max_bytes: int = 5 * 1024 * 1024) -> tuple:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = r.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise IkeaError("file too large")
        return data, r.geturl(), r.headers.get("Content-Type", "")


def _meta(page: str, prop: str) -> Optional[str]:
    m = re.search(rf'<meta property="og:{prop}" content="([^"]*)"', page)
    return html.unescape(m.group(1)) if m else None


DOC_HEADERS = {"assembly": "Assembly instructions", "customerDisassembly": "Disassembly instructions",
               "manual": "Advice and care", "other": "Other documents", "declaration": "Declaration of conformity"}
TEXT_DOC_GROUPS = ("manual", "other")         # text documents: indexed for the Diagnose chat


def _json_after(page: str, key: str):
    """The JSON value that follows "key": in the page's embedded product data (or None)."""
    i = page.find(f'"{key}":')
    if i < 0:
        return None
    try:
        return json.JSONDecoder().raw_decode(page, i + len(key) + 3)[0]
    except ValueError:
        return None


def _props(page: str, key: str) -> dict:
    v = _json_after(page, key)
    return (v or {}).get("contentProps") or {} if isinstance(v, dict) else {}


def fetch_product(article: str) -> dict:
    """Everything the official product page says that helps after purchase: documents (assembly,
    disassembly, care ...), good-to-know notes, materials, care, safety, packaging."""
    body = final = None
    for market in [MARKET] + FALLBACK_MARKETS:
        try:
            body, final, _ = _get(f"https://www.ikea.com/{market}/p/{article}/")
            break
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise IkeaError(f"ikea.com answered HTTP {e.code} for {display(article)}. Try again later.") from e
            time.sleep(0.3)
    if body is None:
        checked = ", ".join(m.split("/")[0].upper() for m in [MARKET] + FALLBACK_MARKETS)
        raise IkeaError(f"No IKEA product page for {display(article)} (checked {checked}): it is probably discontinued "
                        f"(IKEA removes those pages) or a part number. If you have its instruction PDF link (on a second-hand "
                        f"listing, or saved earlier), paste the link here, together with the number to remember it.")
    page = body.decode("utf-8", "replace")
    title = re.sub(r"\s+-\s+IKEA.*$", "", (_meta(page, "title") or "").strip())

    documents = []
    for group, g in (_props(page, "assemblyAndDocuments").get("attachments") or {}).items():
        for a in (g or {}).get("attachments") or []:
            if str(a.get("url", "")).lower().endswith(".pdf"):
                documents.append({"group": group, "header": g.get("header") or DOC_HEADERS.get(group, group),
                                  "label": a.get("label") or "", "url": a["url"]})
    if not any(d["group"] == "assembly" for d in documents):          # older page layout: plain links
        for u in dict.fromkeys(re.findall(r'https://www\.ikea\.com/[a-z]{2}/[a-z]{2}/assembly_instructions/[^"\'\s<>]+?\.pdf', page)):
            documents.append({"group": "assembly", "header": DOC_HEADERS["assembly"], "label": "", "url": u})

    videos = [v["url"] if isinstance(v, dict) else v for v in _props(page, "assemblyAndDocuments").get("assemblyVideos") or []
              if (isinstance(v, dict) and str(v.get("url", "")).startswith("http")) or (isinstance(v, str) and v.startswith("http"))]
    good = [{"name": g.get("name") or "", "text": g.get("text")} for g in _props(page, "goodToKnow").get("goodToKnow") or []
            if g.get("text") and not str(g.get("name", "")).startswith("Other information")]
    mc = _props(page, "materialsAndCare")
    materials = [{"part": str(m.get("part", "")).rstrip(":").strip(), "material": m.get("material")}
                 for grp in mc.get("materials") or [] for m in grp.get("materials") or [] if m.get("material")]
    care = [x for c in mc.get("careInstructions") or [] for x in c.get("texts") or []]
    safety = [x.get("text") for x in _props(page, "safetyAndCompliance").get("safetyAndCompliance") or [] if x.get("text")]
    pk = _json_after(page, "packaging") or {}
    packages = [{"name": q.get("name"), "type": q.get("typeName"), "quantity": (q.get("quantity") or {}).get("value", 1),
                 "measurements": {m.get("type"): m.get("text") for grp in q.get("measurementGroups") or []
                                  for m in grp.get("measurements") or []}}
                for q in (pk.get("packages") or [] if isinstance(pk, dict) else [])]
    return {"article": article, "article_display": display(article), "title": title or display(article),
            "image": _meta(page, "image"), "url": _meta(page, "url") or final,
            "description": (_meta(page, "description") or "")[:240],
            "documents": documents, "pdfs": [d["url"] for d in documents if d["group"] == "assembly"],
            "videos": videos, "good_to_know": good, "materials": materials, "care": care, "safety": safety,
            "packages": packages}


def facts_text(p: dict) -> str:
    """The product page's useful facts as plain sentences (indexed so the chat can cite them)."""
    out = [f"{p['title']}, IKEA article number {p['article_display']}."]
    out += [f"{g['name']}: {g['text']}" if g["name"] else g["text"] for g in p.get("good_to_know") or []]
    if p.get("care"):
        out.append("Care: " + " ".join(p["care"]))
    if p.get("materials"):
        out.append("Materials: " + "; ".join(f"{m['part']} {m['material']}".strip() for m in p["materials"]) + ".")
    out += [f"Safety: {x}" for x in p.get("safety") or []]
    if p.get("packages"):
        out.append("Packaging: " + "; ".join(
            f"{q['quantity']} x {q['name']} {q.get('type') or ''}".strip() + " (" +
            ", ".join(f"{k} {v}" for k, v in q["measurements"].items()) + ")" for q in p["packages"]) + ".")
    return "\n".join(out)


def ink(png: Path) -> float:
    """Share of dark pixels on a rendered page (blank pages are ~0)."""
    from PIL import Image
    im = Image.open(png).convert("L").resize((200, 280))
    return sum(1 for v in im.getdata() if v < 160) / (200 * 280)


def thumb(png: Path, width: int = 180) -> Path:
    """Small JPEG next to the page PNG: the filmstrip on a phone loads ~8 KB per page instead of ~200 KB."""
    from PIL import Image
    out = png.with_name(png.stem.replace("page_", "thumb_") + ".jpg")
    if not out.exists():
        im = Image.open(png).convert("L")
        im.thumbnail((width, width * 2))
        im.save(out, "JPEG", quality=72, optimize=True)
    return out


def _thumb_url(mid: str, n: int) -> str:
    return f"/pages/{mid}/thumb_{n:04d}.jpg"


def _kind(pdf_page: int, text_chars: int, ink_share: float) -> str:
    """cover (first page of each PDF) / safety (text-heavy) / blank / step (a drawing)."""
    if pdf_page == 1:
        return "cover"
    if text_chars >= SAFETY_TEXT_CHARS or (text_chars >= SAFETY_TEXT_MIN and ink_share < TEXT_PAGE_INK):
        return "safety"
    return "blank" if ink_share < BLANK_INK else "step"


def manual_id(article: str) -> str:
    return f"ikea-{article.lower()}"


def _dir(s, article: str) -> Path:
    return s.data_dir / "ikea" / article.lower()


MANUAL_VERSION = 2           # 2 = all documents + product facts; older caches are fetched again


def cached(s, article: str) -> Optional[dict]:
    f = _dir(s, article) / "manual.json"
    if not f.exists():
        return None
    m = json.loads(f.read_text())
    if m.get("version", 1) < MANUAL_VERSION:
        return None
    changed = False
    for p in m["pages"]:                                    # thumbnails for manuals saved before they existed
        if "thumb_url" not in p:
            png = s.data_dir / "pages" / m["id"] / f"page_{p['n']:04d}.png"
            if png.exists():
                thumb(png)
                p["thumb_url"] = _thumb_url(m["id"], p["n"])
                changed = True
    for p in m["pages"]:                                    # re-derive with the current thresholds
        kind = _kind(p.get("pdf_page", 2), p["text_chars"], p["ink"])
        changed |= kind != p["kind"]
        p["kind"] = kind
    if changed:
        steps = [p for p in m["pages"] if p["kind"] == "step" and p.get("set", "assembly") == "assembly"]
        m["step_pages"] = len(steps)
        m["text_chars_on_step_pages"] = sum(p["text_chars"] for p in steps)
        f.write_text(json.dumps(m, indent=1))
    return m


SUMMARY_KEYS = ("id", "article", "article_display", "title", "image", "url", "step_pages")


def summary(m: dict) -> dict:
    return {k: m.get(k) for k in SUMMARY_KEYS}


def list_cached(s) -> List[dict]:
    out = []
    for f in sorted((s.data_dir / "ikea").glob("*/manual.json"), key=lambda p: -p.stat().st_mtime):
        out.append(summary(json.loads(f.read_text())))
    return out


def _download(url: str, dest: Path) -> Path:
    data, _, _ = _get(url, MAX_PDF_BYTES)
    if not data.startswith(b"%PDF-"):
        raise IkeaError("IKEA returned something that is not a PDF.")
    dest.write_bytes(data)
    return dest


def _download_all(jobs: List[tuple]) -> List[Path]:
    """Download (url, dest) pairs, at most 3 at a time (a combination product can have 8 PDFs)."""
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=3) as pool:
        return list(pool.map(lambda j: _download(*j), jobs))


# Background indexing: the viewer is shown as soon as the pages are rendered (~10 s even for an
# 8-PDF combination product); CLIP vectors ("Where am I?") and the text index (the chat) follow.
# Measured on FAXÄLVEN (8 PDFs, 84 pages): 42 s all at once, of which 29 s is text indexing.
_jobs: dict = {}
_jobs_lock = threading.Lock()


def indexing(article: str) -> bool:
    with _jobs_lock:
        job = _jobs.get(article)
        return bool(job and job.is_alive())


def _start_indexing(client, s, article: str, on_done=None) -> None:
    with _jobs_lock:
        if article in _jobs and _jobs[article].is_alive():
            return
        job = threading.Thread(target=_index, args=(client, s, article, on_done), daemon=True, name=f"ikea-{article}")
        _jobs[article] = job
        job.start()


def _index(client, s, article: str, on_done=None) -> None:
    """CLIP vectors of the step pages, then care/other PDFs + product facts as text chunks."""
    from homefix import vision
    from homefix.ingestion.chunker import pack_sentences
    from homefix.ingestion.embedders import build_text_embedder
    from homefix.ingestion.pipeline import ingest_pdf
    from homefix.schemas import ManualChunk, ManualMeta
    from homefix.vectorstore.collections import ensure_collections
    from homefix.vectorstore.store import upsert_chunks

    f = _dir(s, article) / "manual.json"
    m = json.loads(f.read_text())
    mid, d = m["id"], _dir(s, article)
    try:
        vision.index_pages(client, s, mid, "IKEA", m["title"], "furniture", {p["n"] for p in m["pages"] if p["kind"] == "step"})
        m["photo_search"] = True
        f.write_text(json.dumps(m, indent=1))                # "Where am I?" works from here on

        ensure_collections(client, s)
        emb = build_text_embedder(s.text_embedder, s.text_dim)
        docs = [x for x in m["documents"] if x["group"] in TEXT_DOC_GROUPS][:3]
        paths = _download_all([(x["url"], d / f"doc_{i + 1}.pdf") for i, x in enumerate(docs)])
        text_chunks = 0
        for i, (doc, pdf) in enumerate(zip(docs, paths)):
            meta = ManualMeta(manual_id=f"{mid}-doc{i + 1}", brand="IKEA",
                              model=f"{m['title'].split(',')[0]} {doc['header'].lower()}",
                              appliance_type="furniture", source_file=pdf.name)
            try:
                text_chunks += ingest_pdf(pdf, meta, client, s, emb)["chunks"]
            except Exception:                                 # a scanned/odd PDF must not block the rest
                pass
        chunks = [ManualChunk(manual_id=mid, page_no=1, section_path=["Product information"], kind="paragraph", text=piece)
                  for piece in pack_sentences(facts_text(m), s.chunk_tokens, s.chunk_overlap_tokens)]
        text_chunks += upsert_chunks(client, s, ManualMeta(manual_id=mid, brand="IKEA", model=m["title"].split(",")[0],
                                                           appliance_type="furniture"), chunks, emb)
        m.update(text_chunks=text_chunks, indexing=False)
    except Exception as e:                                    # keep the viewer usable; retried on next open
        m.update(index_error=str(e)[:200])
    f.write_text(json.dumps(m, indent=1))
    if on_done:
        on_done()


def ensure_manual(client, s, article: str, dpi: int = 110, pdfs: Optional[List[str]] = None, on_indexed=None) -> dict:
    """Everything for one article number, fetched once and cached.
       Now:        product page -> assembly (+ disassembly) PDFs -> page images  (the viewer)
       Background: CLIP vectors ("Where am I?"), care/other PDFs + product facts -> text (the chat)."""
    hit = cached(s, article)
    if hit:
        if hit.get("indexing") and not indexing(article):    # server restarted while indexing: resume
            _start_indexing(client, s, article, on_indexed)
        return hit
    import fitz

    product = product_from_pdfs(pdfs) if pdfs else fetch_product(article)
    if not product["pdfs"]:
        raise IkeaError(f"{product['title']} ({display(article)}) has no assembly instructions on ikea.com: "
                        "it may not need assembly.")
    mid = manual_id(article)
    d = _dir(s, article)
    d.mkdir(parents=True, exist_ok=True)
    out_dir = s.data_dir / "pages" / mid
    out_dir.mkdir(parents=True, exist_ok=True)

    # drawings: assembly, then IKEA's own disassembly instructions if there are any (downloaded in parallel)
    sets = [(set_name, i, url) for set_name, group in (("assembly", "assembly"), ("disassembly", "customerDisassembly"))
            for i, url in enumerate([x["url"] for x in product["documents"] if x["group"] == group][:4])]
    paths = _download_all([(url, d / f"{set_name}_{i + 1}.pdf") for set_name, i, url in sets])
    pages, n = [], 0
    for (set_name, i, _), pdf in zip(sets, paths):
        with fitz.open(pdf) as doc:
            for j, pg in enumerate(doc):
                n += 1
                png = out_dir / f"page_{n:04d}.png"
                pg.get_pixmap(dpi=dpi).save(png)
                thumb(png)
                chars = len(pg.get_text().strip())
                dark = round(ink(png), 4)
                kind = _kind(j + 1, chars, dark)
                pages.append({"n": n, "set": set_name, "pdf": i + 1, "pdf_page": j + 1, "kind": kind,
                              "text_chars": chars, "ink": dark, "image_url": f"/pages/{mid}/page_{n:04d}.png",
                              "thumb_url": _thumb_url(mid, n)})

    assembly_steps = [p for p in pages if p["kind"] == "step" and p["set"] == "assembly"]
    if not product.get("image") and pages:                  # PDF-only products: use the manual's cover as picture
        product["image"] = pages[0]["image_url"]
    manual = {**product, "id": mid, "version": MANUAL_VERSION, "pages": pages, "step_pages": len(assembly_steps),
              "disassembly_pages": sum(p["kind"] == "step" and p["set"] == "disassembly" for p in pages),
              "text_chars_on_step_pages": sum(p["text_chars"] for p in assembly_steps),
              "text_chunks": 0, "indexing": True, "photo_search": False, "fetched_at": int(time.time())}
    (d / "manual.json").write_text(json.dumps(manual, indent=1))
    _start_indexing(client, s, article, on_indexed)
    return {**manual, "new": True}


def match(client, s, article: str, image=None, query: Optional[str] = None, k: int = 3) -> List[dict]:
    """Which step pages look like the user's photo (or match a text description)?"""
    from homefix import vision
    m = cached(s, article)
    if not m:
        raise IkeaError("Open the instructions first.")
    if image is not None:
        vec = vision.embed_images([image])[0]
    elif query:
        vec = vision.embed_text(query)
    else:
        raise IkeaError("Send a photo or a description.")
    if not m.get("photo_search", True):                     # still being indexed in the background
        raise IkeaError("Photo search for this product is still being prepared. Try again in a few seconds.")
    steps = {p["n"] for p in m["pages"] if p["kind"] == "step"}
    hits = [h for h in vision.search_pages(client, s, vec, manual_id=m["id"], k=k + 6) if h.payload["page_no"] in steps][:k]
    return [{"n": h.payload["page_no"], "similarity": round(float(h.score), 3),
             "image_url": f"/pages/{m['id']}/page_{h.payload['page_no']:04d}.png",
             "thumb_url": _thumb_url(m["id"], h.payload["page_no"])} for h in hits]
