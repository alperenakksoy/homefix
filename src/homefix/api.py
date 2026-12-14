"""HomeFix API: the RAG stages for the n8n workflow, plus manuals, history and memory.

    uvicorn homefix.api:app --host 0.0.0.0 --port 8000

RAG pipeline (n8n/workflows/04-diagnose-rag.json calls one endpoint per node).
Every stage takes the STATE returned by the previous one and adds to it:

    POST /rag/analyze   1. query understanding  {text, category, memory, follow_up, photo, visual_pages} -> state
    POST /rag/retrieve  2. hybrid retrieval      BM25 + dense + error-code lane, RRF, filter relaxation, dedupe
    POST /rag/rerank    3. cross-encoder rerank
    POST /rag/context   4. compression           best sentences, token budget, [S1] ids, the LLM prompt
          (n8n: one LLM call with state.context.prompt)
    POST /rag/answer    6. grounding             {state, llm_text, llm_error} -> DiagnoseResponse

Also: GET /rag/events (live Server-Sent Events of every stage, for the /architecture page),
GET /rag/stats (index facts for that page), POST /search (used by the older agent workflow 02), POST /search_images (CLIP),
GET /pages/<manual_id>/page_0031.png (rendered manual pages).
"""
from __future__ import annotations

import re
import time
import uuid
from functools import lru_cache
from typing import List, Optional

from fastapi import Body, FastAPI, Request
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from qdrant_client import QdrantClient

from homefix.config import get_settings
from homefix.events import bus, photo_key
from homefix import damage as dmg
from homefix.rag import cache as answer_cache
from homefix.rag import display_text
from homefix.rag import gold as rag_gold
from homefix.rag import playground
from homefix.rag.answer import build_response, parse_llm
from homefix.rag.answer import support as word_support
from homefix.rag.context import build_context
from homefix.rag.query import Query, analyze
from homefix.rag.rerank import rerank
from homefix.rag.search import hybrid_search

s = get_settings()
client = QdrantClient(url=s.qdrant_url, api_key=s.qdrant_api_key or None, check_compatibility=False)
app = FastAPI(title="HomeFix RAG")
# Rendered manual pages (data/pages/<manual_id>/page_0031.png) for the evidence panel.
(s.data_dir / "pages").mkdir(parents=True, exist_ok=True)
app.mount("/pages", StaticFiles(directory=s.data_dir / "pages"), name="pages")

NONE_VALUES = {"", "none", "null", "n/a", "unknown"}


def _clean(v: Optional[str]) -> Optional[str]:
    return None if v is None or v.strip().lower() in NONE_VALUES else v.strip()


@lru_cache(maxsize=1)
def known_brands() -> tuple:
    """Brands we have manuals for (Qdrant facet over the indexed brand field)."""
    try:
        return tuple(h.value for h in client.facet(s.manuals_collection, key="brand", limit=200).hits)
    except Exception:
        return ()


# --------------------------------------------------------------------------- #
# Basic limits for when the app is shared (Cloudflare link): a small in-memory rate limiter per visitor.
# Behind the tunnel every request comes from localhost, so the visitor is taken from Cloudflare's header.
# --------------------------------------------------------------------------- #
from homefix.limits import Limiter, RateLimited
from homefix.limits import visitor as _visitor

_limiter = Limiter()
MAX_UPLOAD_BYTES = 50 * 1024 * 1024


def rate_limit(request: Optional[Request], bucket: str, limit: int, window_s: int = 600) -> None:
    who = _visitor(request.headers, request.client.host if request.client else None) if request else "local"
    try:
        _limiter.hit(bucket, who, limit, window_s)
    except RateLimited as e:
        raise HTTPException(429, str(e))


@app.get("/health")
def health() -> dict:
    return {"ok": True, "version": "1.0.0", "manuals": s.manuals_collection, "text_embedder": s.text_embedder,
            "sparse": s.sparse_encoder, "reranker": s.reranker, "context_tokens": s.context_tokens}


@lru_cache(maxsize=1)
def index_stats() -> dict:
    """Facts about the index and the pipeline, for the architecture page (cached; cleared on upload)."""
    from collections import Counter

    from homefix.rag.answer import SYSTEM_PROMPT
    from homefix.rag.context import MAX_SOURCES, NAIVE_TOP_K
    from homefix.rag.rerank import CE_MODEL, MIN_RELEVANCE
    from homefix.rag.search import LANE_WEIGHT, RRF_K
    from homefix.tokens import count_tokens

    tokens, kinds, manuals, codes, off = [], Counter(), set(), set(), None
    while True:
        pts, off = client.scroll(s.manuals_collection, limit=1000, offset=off, with_vectors=False,
                                 with_payload=["manual_id", "text", "kind", "error_codes"])
        for p in pts:
            d = p.payload or {}
            tokens.append(count_tokens(d.get("text") or ""))
            kinds[d.get("kind") or "paragraph"] += 1
            manuals.add(d.get("manual_id"))
            codes.update(d.get("error_codes") or [])
        if off is None:
            break
    edges = [0, 25, 50, 75, 100, 125, 150, 175, 200, 10_000]
    hist = [{"from": a, "to": b if b < 10_000 else None, "count": sum(a <= x < b for x in tokens)}
            for a, b in zip(edges, edges[1:])]

    def count(coll: str) -> int:
        try:
            return client.count(coll).count
        except Exception:
            return 0

    tokens.sort()
    return {
        "collections": {"manuals": {"name": s.manuals_collection, "points": len(tokens)},
                        "forum": {"name": s.forum_collection, "points": count(s.forum_collection)},
                        "pages": {"name": s.page_images_collection, "points": count(s.page_images_collection)}},
        "manuals": len(manuals), "error_codes": len(codes), "kinds": dict(kinds),
        "chunk_tokens": {"median": tokens[len(tokens) // 2] if tokens else 0, "max": tokens[-1] if tokens else 0,
                         "total": sum(tokens), "histogram": hist},
        "settings": {"chunk_tokens": s.chunk_tokens, "chunk_overlap_tokens": s.chunk_overlap_tokens,
                     "context_tokens": s.context_tokens, "min_relevance": MIN_RELEVANCE, "rrf_k": RRF_K,
                     "lane_weights": LANE_WEIGHT, "max_sources": MAX_SOURCES, "naive_top_k": NAIVE_TOP_K},
        "models": {"dense": "BAAI/bge-small-en-v1.5 (384-d, CPU)", "sparse": "Qdrant/bm25",
                   "reranker": CE_MODEL, "image": "CLIP ViT-B/32 (512-d)",
                   "llm": "openai/gpt-oss-20b on Groq, called once by n8n", "vision": "qwen/qwen3.8-27b on Groq"},
        "system_prompt_tokens": count_tokens(SYSTEM_PROMPT),
    }


@app.get("/rag/stats")
def rag_stats() -> dict:
    return index_stats()


# --------------------------------------------------------------------------- #
# The RAG stages
# --------------------------------------------------------------------------- #
def _ms(t0: float) -> str:
    return f"{(time.perf_counter() - t0) * 1000:.0f} ms"


def _client(state: dict) -> Optional[str]:
    return (state.get("input") or {}).get("client_id")


def _elapsed(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1000, 1)


# Same rule as the n8n "Gas mentioned?" node: the architecture page shows where the run stops.
GAS_RE = re.compile(r"\b(gas|propane|carbon monoxide|co alarm)\b", re.I)


# What the architecture page shows of a candidate (no chunk text: events stay a few KB,
# which also keeps them flowing through proxies/tunnels that hold back large frames).
_EVENT_FIELDS = {"point_id", "cite", "source", "manual_id", "brand", "model", "page_no", "kind", "title", "lanes",
                 "rrf", "exact_code", "also_in", "relevance", "retrieval_rank", "rerank_rank", "score"}


def _slim(state: dict, candidates: bool = True) -> dict:
    out = {k: v for k, v in state.items() if k != "candidates"}
    if candidates and "candidates" in state:
        out["candidates"] = {src: [{k: v for k, v in c.items() if k in _EVENT_FIELDS} for c in lst]
                             for src, lst in state["candidates"].items()}
    return out


@app.get("/rag/events/poll")
def rag_events_poll(since: float = 0) -> list:
    """Same events as /rag/events, for clients behind a proxy that buffers streams (e.g. a tunnel)."""
    return bus.since(since)


@app.get("/rag/events")
async def rag_events():
    """Server-Sent Events: every RAG stage, live, for the architecture page."""
    from fastapi.responses import StreamingResponse
    # Exactly "text/event-stream" (no "; charset"): tunnels such as cloudflared only stream
    # responses they recognise as SSE, and buffer everything else.
    return StreamingResponse(bus.stream(), headers={"Content-Type": "text/event-stream",
                                                    "Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


class AnalyzeIn(BaseModel):
    text: str = ""
    category: Optional[str] = None
    memory: Optional[str] = None
    follow_up: Optional[str] = None
    photo: Optional[dict] = None           # what the vision model read: error_code, brand, model, ...
    visual_pages: List[dict] = []          # CLIP matches for the photo
    photo_quality: Optional[dict] = None   # blur / dark / small check of the photo (vision.photo_quality)
    client_id: Optional[str] = None        # anonymous browser id: lets each live page follow its own questions


@app.post("/rag/analyze")
def rag_analyze(inp: AnalyzeIn) -> dict:
    t0 = time.perf_counter()
    q = analyze(inp.text, _clean(inp.category), inp.photo, inp.memory, inp.follow_up, known_brands(),
                suggestion_bank()["codes"])
    found = [f"{k}={getattr(q, k) if k != 'error_code' else ','.join(q.error_codes)} ({v})" for k, v in q.origin.items()]
    if inp.photo_quality:
        found.append("photo quality: " + (", ".join(inp.photo_quality.get("issues") or []) or "ok"))
    if (inp.photo or {}).get("error"):
        found.append("photo not read (vision call failed)")
    elif (inp.photo or {}).get("retried"):
        found.append("photo read on the 2nd try (waited for the vision model's per-minute limit)")
    out = {"run_id": uuid.uuid4().hex[:12], "input": inp.model_dump(), "query": q.to_dict(),
           "trace": [{"title": "1. Query understanding (rules, no LLM)",
                      "detail": f"{'; '.join(found) or 'no code/brand/model found'} · keywords: \"{q.search_text}\" · {_ms(t0)}"}]}
    bus.publish(out["run_id"], "understand", {**out, "gas": bool(GAS_RE.search(q.question or ""))}, _elapsed(t0),
                client=inp.client_id)
    return out


class PhotoCheckIn(BaseModel):
    text: str = ""
    category: Optional[str] = None
    photo: Optional[dict] = None
    photo_quality: Optional[dict] = None


def clean_text(v) -> Optional[str]:
    v = " ".join(str(v or "").split())[:120]
    return None if v.lower() in ("", "null", "none", "unknown") else v


@app.post("/rag/photo_check")
def rag_photo_check(inp: PhotoCheckIn) -> dict:
    """What the photo says, for the user to CONFIRM before anything is searched (workflow 04, read_only).

    The vision model can misread a display; a wrong code sends retrieval to the wrong page and the
    answer looks confident anyway. Showing "I read E30 on a Midea washer: right?" costs nothing
    (the read is reused on confirm, no second vision call) and puts the user in charge of the input."""
    q = analyze(inp.text, _clean(inp.category), inp.photo, None, None, known_brands(), suggestion_bank()["codes"])
    photo = inp.photo or {}
    from_photo = (q.origin.get("error_code") or "").startswith(("photo", "text + photo"))
    read = {"error_code": q.error_codes[-1] if q.error_codes and from_photo else None,
            "raw_code": photo.get("error_code") if q.photo_read else None,
            "brand": photo.get("brand") if (photo.get("brand") or "").lower() not in ("", "null", "none", "unknown") else None,
            "model": photo.get("model") if (photo.get("model") or "").lower() not in ("", "null", "none", "unknown") else None,
            "appliance_type": q.appliance_type, "description": photo.get("description"),
            "message": clean_text(photo.get("message")), "message_en": clean_text(photo.get("message_en")),
            "damage": [{**d, "label": dmg.words(d), "advice": dmg.advice(d)} for d in dmg.normalize(photo.get("damage"))]}
    # Words instead of a code: which manual entries contain this message? (search only, no model call)
    matches = []
    if q.message and not read["error_code"]:
        try:
            matches = display_text.find(client, s, q.message, q.appliance_type, read["brand"])
        except Exception as e:
            print("display message search failed:", e)
    known = suggestion_bank()["codes"].get(q.appliance_type or "", [])
    return {"read": read, "readable": not photo.get("error"), "quality": inp.photo_quality,
            "notes": photo_notes({"input": inp.model_dump(), "query": q.to_dict()}),
            "known_codes": known[:60], "matches": matches}


# --------------------------------------------------------------------------- #
# /architecture extras: "Break the RAG" (switch stages off) and "With and without RAG"
# --------------------------------------------------------------------------- #
# Evaluation questions with a story, and the switch that breaks each one (measured, see rag/playground.py)
PLAYGROUND_PRESETS = {
    "c7": "Turn off Exact code",
    "c5": "Keep only Meaning",
    "n7": "Turn off Keywords",
    "n1": "Turn off Meaning",
    "x2": "Turn off Reranker",
    "n9": "Turn off Compression",
}


@lru_cache(maxsize=1)
def _eval_gold() -> dict:
    """question id -> (question, correct pages). Computed from the index once; cleared when manuals change."""
    chunks = rag_gold.all_chunks(client, s.manuals_collection)
    return {q["id"]: (q, rag_gold.gold_pages(q, chunks)) for q in rag_gold.load_questions(s.data_dir)}


@app.get("/rag/playground/questions")
def playground_questions() -> list:
    gold = _eval_gold()
    return [{"id": i, "text": gold[i][0]["text"], "category": gold[i][0].get("category"), "try": hint,
             "in_manuals": bool(gold[i][1])} for i, hint in PLAYGROUND_PRESETS.items() if i in gold]


class PlaygroundIn(BaseModel):
    question_id: Optional[str] = None      # an evaluation question: its correct pages are known
    text: str = ""                         # or any text (then nothing can be marked right or wrong)
    category: Optional[str] = None
    bm25: bool = True
    dense: bool = True
    code: bool = True
    rerank: bool = True
    compress: bool = True


@app.post("/rag/playground")
def rag_playground(inp: PlaygroundIn, request: Request) -> dict:
    """The full pipeline and the one with the chosen parts switched off, side by side. No LLM call."""
    sw = playground.Switches(inp.bm25, inp.dense, inp.code, inp.rerank, inp.compress)
    if not sw.lanes:
        raise HTTPException(400, "Keep at least one search on.")
    rate_limit(request, "playground", 120)
    gold, text, category = None, inp.text.strip()[:400], _clean(inp.category)
    if inp.question_id:
        if inp.question_id not in _eval_gold():
            raise HTTPException(404, "Unknown question.")
        question, pages = _eval_gold()[inp.question_id]
        text, category, gold = question["text"], question.get("category"), pages or None
    if not text:
        raise HTTPException(400, "Type a question.")
    q = analyze(text, category, known_brands=known_brands())
    full = playground.run(client, s, q, playground.Switches(), gold)
    return {"question": text, "has_gold": gold is not None, "full": full,
            "yours": full if sw == playground.Switches() else playground.run(client, s, q, sw, gold)}


class CompareCheckIn(BaseModel):
    plain_text: str
    rag_steps: List[str] = []              # HomeFix's own steps: judged with the same measure
    passages: List[str] = []               # the manual passages HomeFix used for the same question


@app.post("/rag/compare_check")
def rag_compare_check(inp: CompareCheckIn) -> dict:
    """Split the plain model's answer into steps and measure how much of each step's wording (and of each
    HomeFix step, for a fair comparison) is in the manual passages (the same word-support measure stage 6 uses). Low = "not in the manual", NOT "wrong"."""
    p = parse_llm(inp.plain_text[:6000])
    def share(text: str) -> Optional[float]:
        return word_support(text, inp.passages) if inp.passages else None

    return {"diagnosis": p["diagnosis"], "steps": [{"text": st["text"], "support": share(st["text"])} for st in p["steps"]],
            "rag_support": [share(t) for t in inp.rag_steps]}


@app.post("/rag/retrieve")
def rag_retrieve(state: dict = Body(...)) -> dict:
    t0 = time.perf_counter()
    q = Query.from_dict(state["query"])
    man = hybrid_search(client, s, q, "manual", k=20)
    forum = hybrid_search(client, s, q, "forum", k=5)
    lanes = ", ".join(f"{k} {v}" for k, v in man["lanes"].items())
    detail = (f"manuals: {len(man['candidates'])} candidates (lanes: {lanes}; RRF fused) · filter: {man['filter']}"
              f" · {man['duplicates_merged']} duplicate chunks merged · community: {len(forum['candidates'])} · {_ms(t0)}")
    out = {**state, "candidates": {"manual": man["candidates"], "forum": forum["candidates"]},
           "retrieval": {"filter": man["filter"], "lanes": man["lanes"], "duplicates_merged": man["duplicates_merged"]},
           "trace": state.get("trace", []) + [{"title": "2. Hybrid retrieval (BM25 + dense + error code)", "detail": detail}]}
    bus.publish(state.get("run_id", "?"), "retrieve", _slim(out), _elapsed(t0), client=_client(state))
    return out


@app.post("/rag/rerank")
def rag_rerank(state: dict = Body(...)) -> dict:
    t0 = time.perf_counter()
    q = Query.from_dict(state["query"])
    man = rerank(q, state["candidates"]["manual"], s.reranker)
    forum = rerank(q, state["candidates"]["forum"], s.reranker)
    top = ", ".join(f"{c['cite'].split(':', 1)[1]} {c['relevance']:.2f}" for c in man[:3])
    out = {**state, "candidates": {"manual": man, "forum": forum},
           "trace": state.get("trace", []) + [{"title": f"3. Rerank ({s.reranker})",
                                               "detail": f"top: {top or 'none'} · {_ms(t0)}"}]}
    bus.publish(state.get("run_id", "?"), "rerank", _slim(out), _elapsed(t0), client=_client(state))
    return out


@app.post("/rag/context")
def rag_context(state: dict = Body(...)) -> dict:
    t0 = time.perf_counter()
    q = Query.from_dict(state["query"])
    inp = state.get("input") or {}
    photo, pages = inp.get("photo") or {}, inp.get("visual_pages") or []
    visual = ({**pages[0], "notes": photo.get("page_notes")}
              if pages and photo.get("page_relevant") and photo.get("page_notes") else None)
    ctx = build_context(q, state["candidates"]["manual"], state["candidates"]["forum"],
                        s.context_tokens, s.reranker, visual)
    tk = ctx["tokens"]
    detail = (f"{len(ctx['sources'])} passages · {tk['context']} context tokens (budget {s.context_tokens}) vs "
              f"{tk['naive_top5_chunks']} for top-5 whole chunks: {tk['saved_pct']}% fewer · "
              f"{'enough evidence' if ctx['enough_evidence'] else 'NOT enough evidence: no LLM call'} · {_ms(t0)}")
    if dmg.danger(q.damage):     # fixed safety answer in stage 6: the LLM is not asked
        ctx["enough_evidence"] = False
        detail += " · dangerous damage on the photo: fixed safety answer"
    if ctx["enough_evidence"]:   # same problem + same evidence asked before? reuse that answer (0 tokens)
        key = answer_cache.cache_key(state["query"], ctx)
        hit = store.cache_get(key, answer_cache.TTL_S)
        ctx["cache"] = {"key": key, "hit": hit is not None, "llm_text": hit}
        if hit is not None:
            detail += " · cache hit: this exact evidence was answered before, no LLM call"
    out = {**state, "context": ctx,
           "trace": state.get("trace", []) + [{"title": "4. Context compression (token budget)", "detail": detail}]}
    bus.publish(state.get("run_id", "?"), "compress", _slim(out, candidates=False), _elapsed(t0), client=_client(state))
    return out


class AnswerIn(BaseModel):
    state: dict
    llm_text: Optional[str] = None
    llm_error: Optional[str] = None
    llm_skipped: bool = False
    cached: bool = False       # llm_text came from the answer cache (stage 4), not a new LLM call


def photo_notes(state: dict) -> list:
    """What went right or wrong with the user's photo, in words they can act on."""
    inp, q = state.get("input") or {}, state.get("query") or {}
    photo, quality = inp.get("photo"), inp.get("photo_quality") or {}
    if photo is None and not quality:
        return []                                       # no photo with this question
    photo, notes = photo or {}, []
    err = str(photo.get("error") or "")
    if err:
        busy = re.search(r"rate.?limit|429|tokens per minute|TPM|ITPM", err, re.I)
        notes.append({"level": "warn", "text": (
            "Your photo wasn't read: the free vision model is at its per-minute limit. Wait about 30 seconds "
            "and ask again, or type the code from the display." if busy else
            "Your photo couldn't be read this time. Type the code or model from the display, or try again.")})
    read = q.get("photo_read")
    if read and read.upper().replace(" ", "") not in [c.upper() for c in q.get("error_codes") or []]:
        if (q.get("origin") or {}).get("error_code", "").startswith(("photo", "text + photo")) and \
                f"read as {read}" in q["origin"]["error_code"]:
            notes.append({"level": "info", "text": f"On the photo I read \u201c{read}\u201d; the closest code in "
                                                   f"your manuals is {q['error_codes'][-1]}, so I used that."})
        else:
            notes.append({"level": "warn", "text": f"On the photo I read \u201c{read}\u201d, which isn't a code in "
                                                   f"these manuals. Check the display and type the code if you can."})
    got = not err and any(photo.get(k) for k in ("error_code", "brand", "model", "message", "damage"))
    advice = quality.get("advice") or []
    if advice:
        notes.append({"level": "info" if got else "warn", "text": " ".join(advice[:2])})
    elif not err and not got and not q.get("error_codes"):
        notes.append({"level": "info", "text": "No code, brand or model was visible on the photo. If the display "
                                               "shows a code, a close-up of it helps most."})
    return notes


@app.post("/rag/answer")
def rag_answer(inp: AnswerIn) -> dict:
    t0 = time.perf_counter()
    res = build_response(inp.state, inp.llm_text, inp.llm_error, inp.llm_skipped, cached=inp.cached)
    res["cached"] = inp.cached
    key = ((inp.state.get("context") or {}).get("cache") or {}).get("key")
    if key and not inp.cached and inp.llm_text and not inp.llm_error and res["answer_mode"] == "llm" and res["steps"]:
        try:
            store.cache_put(key, inp.llm_text, answer_cache.MAX_ROWS)   # only grounded answers with steps
        except Exception as e:
            print("answer cache write failed:", e)
    q = inp.state.get("query") or {}
    try:   # tell the user when the device/brand/code isn't covered by the manuals here
        res["coverage"] = [n for n in coverage_notes(q.get("question", ""), q.get("appliance_type"))
                           if n["level"] in ("warn", "missing")]
    except Exception:
        res["coverage"] = []
    res["coverage"] = photo_notes(inp.state) + res["coverage"]
    bus.publish(inp.state.get("run_id", "?"), "answer",
                {"response": res, "llm_text": inp.llm_text, "llm_error": inp.llm_error, "llm_skipped": inp.llm_skipped,
                 "cached": inp.cached},
                _elapsed(t0), client=_client(inp.state))
    return res


# --------------------------------------------------------------------------- #
# /search: one retrieval call (tools of the older agent workflow 02)
# --------------------------------------------------------------------------- #
class SearchRequest(BaseModel):
    query: str
    collection: str = "manuals"          # manuals | forum
    error_code: Optional[str] = None
    brand: Optional[str] = None
    appliance_type: Optional[str] = None
    k: int = 5
    compact: bool = False      # True for the LLM tools: short text, only useful fields (saves tokens)


@app.post("/search")
def search(req: SearchRequest) -> dict:
    q = analyze(req.query, _clean(req.appliance_type),
                {"error_code": _clean(req.error_code), "brand": _clean(req.brand)}, known_brands=known_brands())
    source = "manual" if req.collection == "manuals" else "forum"
    res = hybrid_search(client, s, q, source, k=max(req.k * 3, 10))
    hits = rerank(q, res["candidates"], s.reranker, top_n=req.k)
    keep = {"manual_id", "brand", "model", "page_no", "section_path", "kind", "text",
            "post_id", "source", "url", "title", "body", "accepted_answer", "resolved", "score"}
    out = []
    for h in hits:
        p = {**h, "source": h.get("site"), "score": h.get("votes")} if source == "forum" else dict(h)
        if req.compact:   # every token here is re-sent to the LLM on each agent step
            p = {k: v for k, v in p.items() if k in keep and v not in (None, "", [])}
            for f in ("text", "body", "accepted_answer"):
                if isinstance(p.get(f), str) and len(p[f]) > 500:
                    p[f] = p[f][:500] + "…"
            if "section_path" in p:
                p["section_path"] = " > ".join(p["section_path"][-2:])
        p["exact_code_match"] = bool(h.get("exact_code"))
        out.append(p)
    return {"results": out, "filters_relaxed": res["filter"] != filter_name_strict(q), "codes": q.error_codes}


def filter_name_strict(q: Query) -> str:
    from homefix.rag.search import filter_levels
    return filter_levels(q)[0][0]


# --------------------------------------------------------------------------- #
# Categories + manuals (the page's step 1)
# --------------------------------------------------------------------------- #
import json
import re
import shutil

from fastapi import File, Form, HTTPException, UploadFile

from homefix.ingestion.embedders import build_page_embedder, build_text_embedder
from homefix.ingestion.pipeline import ingest_pdf
from homefix.schemas import ManualMeta

# id = the appliance_type stored on every manual chunk
BUILTIN = [
    {"id": "washer", "label": "Washing machine", "icon": "🧺"},
    {"id": "tv", "label": "TV", "icon": "📺"},
    {"id": "dishwasher", "label": "Dishwasher", "icon": "🍽️"},
    {"id": "dryer", "label": "Dryer", "icon": "🌀"},
    {"id": "fridge", "label": "Fridge", "icon": "🧊"},
    {"id": "furniture", "label": "Furniture", "icon": "🪑"},   # enrolled IKEA products (Assembly page)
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


# --------------------------------------------------------------------------- #
# Live suggestions + coverage (src/homefix/suggest.py)
# --------------------------------------------------------------------------- #
from homefix import suggest as sug


@lru_cache(maxsize=1)
def suggestion_bank() -> dict:
    """Symptoms and error codes from every indexed manual (cached; cleared when a manual is added)."""
    chunks, off = [], None
    while True:
        pts, off = client.scroll(s.manuals_collection, limit=1000, offset=off, with_vectors=False,
                                 with_payload=["manual_id", "brand", "appliance_type", "text", "section_path", "error_codes"])
        chunks += [p.payload or {} for p in pts]
        if off is None:
            return sug.build_bank(chunks)


@lru_cache(maxsize=1)
def manuals_cached() -> tuple:
    return tuple(_all_manuals())


def coverage_notes(q: str, category: Optional[str]) -> list:
    return sug.coverage(list(manuals_cached()), list_categories(), q, _clean(category), suggestion_bank()["codes"])


@app.get("/suggest")
def suggest_endpoint(q: str = "", category: Optional[str] = None) -> dict:
    """As the user types: questions the manuals can answer, and what will (not) be searched."""
    cat = _clean(category)
    return {"suggestions": sug.suggestions(suggestion_bank(), q, cat), "coverage": coverage_notes(q, cat)}


@app.post("/manuals")
def upload_manual(request: Request, file: UploadFile = File(...), brand: str = Form(""), model: str = Form(""),
                  category: str = Form(""), new_category: str = Form("")) -> dict:
    """Upload a PDF manual into an existing category, or create a new category with it."""
    rate_limit(request, "upload", 5)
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
    if pdf.stat().st_size > MAX_UPLOAD_BYTES:
        pdf.unlink()
        raise HTTPException(413, f"That PDF is larger than {MAX_UPLOAD_BYTES // 2**20} MB.")
    if pdf.read_bytes()[:5] != b"%PDF-":
        pdf.unlink()
        raise HTTPException(400, "That file is not a valid PDF.")

    meta = ManualMeta(manual_id=manual_id, brand=brand, model=model, appliance_type=category, source_file=pdf.name)
    try:
        r = ingest_pdf(pdf, meta, client, s, build_text_embedder(s.text_embedder, s.text_dim),
                       build_page_embedder(s.page_embedder))
        known_brands.cache_clear()          # a new brand may have arrived
        index_stats.cache_clear()
        suggestion_bank.cache_clear()
        manuals_cached.cache_clear()
        _eval_gold.cache_clear()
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
    client_id: Optional[str] = None     # which browser asked (live architecture page)


@app.post("/search_images")
def search_images(req: ImageSearchRequest) -> dict:
    from homefix import vision
    appliance = _clean(req.appliance_type)
    runs, photo, quality = [], None, None
    if req.image_b64:
        try:
            photo = vision.decode_image(req.image_b64)        # upright (EXIF), RGB
        except Exception:
            raise HTTPException(400, "That file isn't a photo we can open. Send a JPEG or PNG.")
        quality = vision.photo_quality(photo)
        runs.append(vision.search_pages(client, s, vision.embed_images([photo])[0], appliance, req.k * 2))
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
    if photo is not None:  # a user's photo: the start of a question with a photo
        out["quality"] = quality
        # What the vision model gets: small (fewer image tokens), upright, contrast lifted when dark
        out["photo_b64"] = vision.vision_jpeg_b64(photo, brighten="dark" in quality["issues"])
        bus.publish(photo_key(_clean(req.client_id)), "image", {"results": results, "quality": quality}, None,
                    client=_clean(req.client_id))
    # The best page goes along only when it really looks like the photo (else ~700 image tokens for nothing)
    if req.include_top_image and best and (photo is None or best[0]["sim"] >= vision.PAGE_SIM_FOR_VISION):
        out["top_page_b64"] = vision.page_jpeg_b64(best[0]["hit"].payload["image_path"], max_side=640)
    return out


# --------------------------------------------------------------------------- #
# Assembly: IKEA instructions by article number (src/homefix/ikea.py)
# --------------------------------------------------------------------------- #
from homefix import ikea


def _article(ref: str) -> str:
    art = ikea.parse_article(ref) or (ref.lower() if re.fullmatch(r"(?i)aa-\d+", ref or "") else None)
    if not art:
        raise HTTPException(400, "That doesn't look like an IKEA article number (8 digits, e.g. 002.638.50).")
    return art


def _parse_ref(ref: str) -> dict:
    try:
        r = ikea.parse_ref(ref)
    except ikea.IkeaError as e:
        raise HTTPException(400, str(e))
    if not r:
        raise HTTPException(400, "Paste an IKEA product link, an instruction PDF link from ikea.com, "
                                 "or the 8-digit article number from the label (e.g. 002.638.50).")
    return r


@app.get("/assembly")
def assembly_list() -> list:
    """Products whose instructions were already fetched on this machine."""
    return ikea.list_cached(s)


def _ikea_manual(ref: str, request: Optional[Request] = None) -> dict:
    """Fetch (first time) or load everything IKEA publishes for an article number, a product URL,
    or instruction PDF link(s)."""
    r = _parse_ref(ref)
    if not r.get("pdfs"):                      # a number we only know from PDF links pasted earlier
        r["key"] = ikea.alias(s, r["key"]) or r["key"]
    if not ikea.cached(s, r["key"]):           # only NEW fetches from ikea.com count
        rate_limit(request, "ikea-fetch", 10)
    def refresh_caches():                  # new text chunks / a new "furniture" category
        for cache in (known_brands, index_stats, suggestion_bank, manuals_cached, _eval_gold):
            cache.cache_clear()
    try:
        m = ikea.ensure_manual(client, s, r["key"], pdfs=r.get("pdfs"), on_indexed=refresh_caches)
        if r.get("alias"):
            ikea.remember_alias(s, r["alias"], r["key"])
    except ikea.IkeaError as e:
        raise HTTPException(404, str(e))
    except OSError as e:
        raise HTTPException(502, f"Could not reach ikea.com: {e}")
    m.pop("new", None)
    return m


@app.get("/assembly/{ref:path}")          # :path, so a pasted PDF/product link (with slashes) works too
def assembly_get(ref: str, request: Request) -> dict:
    return _ikea_manual(ref, request)


class MatchIn(BaseModel):
    image_b64: Optional[str] = None
    query: Optional[str] = None
    k: int = 3


@app.post("/assembly/{ref}/match")
def assembly_match(ref: str, req: MatchIn) -> dict:
    """Photo of where you are (or a description) -> the instruction pages that look like it (CLIP)."""
    from homefix import vision
    try:
        img = vision.decode_image(req.image_b64) if req.image_b64 else None
        return {"results": ikea.match(client, s, _article(ref), img, req.query, req.k)}
    except ikea.IkeaError as e:
        raise HTTPException(400, str(e))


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


@app.get("/profile")
def profile(user_id: str) -> dict:
    """What is saved under a personal key (shown before switching devices to that key)."""
    uid = _uid(user_id)
    return {"history": len(store.list_history(uid, limit=1000)), "appliances": len(store.list_appliances(uid)),
            "furniture": len(store.list_furniture(uid))}


class FurnitureIn(BaseModel):
    user_id: str
    ref: str                       # IKEA product link or article number
    room: str = ""
    nickname: str = ""


@app.get("/furniture")
def furniture_list(user_id: str) -> list:
    """This user's enrolled IKEA products."""
    return store.list_furniture(_uid(user_id))


@app.post("/furniture")
def furniture_add(f: FurnitureIn, request: Request) -> dict:
    """Enrol a product by link or number: fetches and indexes everything IKEA publishes for it."""
    m = _ikea_manual(f.ref, request)
    fid = store.add_furniture(_uid(f.user_id), m["article"], m["title"], m.get("image"), f.room, f.nickname)
    return {**ikea.summary(m), "manual_id": m["id"], "id": fid}   # id = this enrolment (for delete)


@app.delete("/furniture/{fid}")
def furniture_delete(fid: str, user_id: str) -> dict:
    return {"deleted": store.delete_furniture(_uid(user_id), fid)}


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
