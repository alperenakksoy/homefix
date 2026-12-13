"""Stage 2 - Hybrid retrieval: three "lanes", fused with Reciprocal Rank Fusion.

    lane   finds                                         good at
    bm25   chunks sharing the query's (stemmed) words    exact words: "zeolith", part names
    dense  chunks with similar MEANING (bge-small)       "won't drain" ~ "water remains in the tub"
    code   chunks whose payload lists the error code     E21 vs E12 (embeddings can't tell them apart)

RRF (Cormack et al., 2009):   score(chunk) = sum over lanes of  weight / (60 + rank)
It only uses RANKS, so BM25 scores (0..30) and cosine scores (0..1) never need
to be put on the same scale. The code lane gets weight 2: an exact code match
is the strongest signal we have.

Metadata filters (appliance type, brand) are applied INSIDE each lane. If the
strict filter finds too little (e.g. a Bosch washer but we only have a Midea
washer manual) we relax it step by step and say so.

Finally, identical text from sibling manuals (5 Bosch dishwashers share one
troubleshooting chapter) is merged into one candidate: duplicates would waste
reranker time and, later, the LLM's tokens.
"""
from __future__ import annotations

import re
from typing import Dict, List, Sequence

from qdrant_client import QdrantClient, models

from homefix.config import Settings
from homefix.ingestion.embedders import build_sparse_encoder, build_text_embedder
from homefix.rag.query import Query
from homefix.vectorstore.collections import V_SPARSE, V_TEXT

RRF_K = 60
LANE_WEIGHT = {"bm25": 1.0, "dense": 1.0, "code": 2.0}
ALL_LANES = ("bm25", "dense", "code")


def _eq(key: str, value: str) -> models.FieldCondition:
    return models.FieldCondition(key=key, match=models.MatchValue(value=value))


def _brand(brand: str) -> models.FieldCondition:
    """Keyword match is case-sensitive: accept "BOSCH", "bosch", "Bosch", "LG"."""
    variants = list({brand, brand.lower(), brand.upper(), brand.title(), brand.capitalize()})
    return models.FieldCondition(key="brand", match=models.MatchAny(any=variants))


def filter_levels(q: Query) -> List[tuple]:
    """Strict -> relaxed. Each level: (name, conditions)."""
    app = q.appliance_type and _eq("appliance_type", q.appliance_type.lower())
    levels = []
    if app and q.brand:
        levels.append((f"{q.appliance_type} + {q.brand}", [app, _brand(q.brand)]))
    if app:
        levels.append((q.appliance_type, [app]))
    elif q.brand:
        levels.append((q.brand, [_brand(q.brand)]))
    levels.append(("no filter", []))
    return levels


def _to_candidate(point, source: str) -> dict:
    p = dict(point.payload or {})
    p.pop("bbox", None)
    # forum payloads have their own "source" (reddit|ifixit|youtube) and "score" (upvotes):
    # rename them so they don't clash with our source (manual|forum) and rerank score.
    if "source" in p:
        p["site"] = p.pop("source")
    if "score" in p:
        p["votes"] = p.pop("score")
    if source == "manual":
        cid = f"manual:{p.get('manual_id')}:p{p.get('page_no')}"
    else:
        cid = f"forum:{p.get('post_id')}"
    return {"cite": cid, "source": source, "point_id": str(point.id), **p, "lanes": {}}


def _norm_key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()[:400]


def fuse(runs: Dict[str, list], weights: Dict[str, float] = LANE_WEIGHT, k: int = RRF_K) -> List[dict]:
    """runs: lane -> ranked candidates. Returns candidates sorted by RRF score."""
    by_id: Dict[str, dict] = {}
    for lane, ranked in runs.items():
        for rank, c in enumerate(ranked):
            e = by_id.setdefault(c["point_id"], {**c, "rrf": 0.0, "lanes": {}})
            e["rrf"] += weights.get(lane, 1.0) / (k + rank + 1)
            e["lanes"][lane] = rank + 1
    return sorted(by_id.values(), key=lambda c: -c["rrf"])


def dedupe(cands: List[dict]) -> List[dict]:
    """Merge identical text from sibling manuals into the best-ranked copy ("also_in")."""
    seen: Dict[str, dict] = {}
    out = []
    for c in cands:
        key = _norm_key(c.get("text") or c.get("body") or "")
        if key and key in seen:
            seen[key].setdefault("also_in", []).append(c["cite"])
            continue
        seen[key] = c
        out.append(c)
    return out


def hybrid_search(client: QdrantClient, s: Settings, q: Query, source: str = "manual", k: int = 20,
                  lanes: Sequence[str] = ALL_LANES, min_hits: int = 3) -> dict:
    coll = s.manuals_collection if source == "manual" else s.forum_collection
    need_dense = "dense" in lanes or ("code" in lanes and q.error_codes)
    dense_vec = build_text_embedder(s.text_embedder, s.text_dim).embed_query(q.semantic_text) if need_dense else None
    idx, val = build_sparse_encoder(s.sparse_encoder).encode_query(q.search_text)
    sparse_vec = models.SparseVector(indices=idx, values=val)
    must_not = [_eq("kind", "page")] if source == "manual" else []

    def run(lane: str, must: list) -> list:
        if lane == "code":
            if not q.error_codes:
                return []
            must = must + [models.FieldCondition(key="error_codes", match=models.MatchAny(any=q.error_codes))]
            # Rank the code matches by MEANING: a keyword ranking returns nothing when the question shares no
            # word with the chunk ("E21" vs a manual printing "E:21-30", which BM25 splits into e / 21 / 30).
            query, using = dense_vec, V_TEXT
        elif lane == "dense":
            query, using = dense_vec, V_TEXT
        else:
            query, using = sparse_vec, V_SPARSE
        pts = client.query_points(coll, query=query, using=using, limit=k, with_payload=True,
                                  query_filter=models.Filter(must=must or None, must_not=must_not or None)).points
        return [_to_candidate(p, source) for p in pts]

    level_name, fused, lane_counts = "no filter", [], {}
    for level_name, must in filter_levels(q):
        runs = {lane: run(lane, must) for lane in lanes}
        fused = fuse(runs)
        lane_counts = {lane: len(r) for lane, r in runs.items()}
        # Enough hits, an exact error-code hit, or the category the user chose has SOME hits: stop.
        # (A small category, e.g. one enrolled IKEA product, must not be widened to every appliance.)
        app_only = bool(q.appliance_type) and level_name == q.appliance_type
        if runs.get("code") or len(fused) >= min_hits or (app_only and fused):
            break
    unique = dedupe(fused)
    cands = unique[:k]
    for c in cands:
        c["exact_code"] = bool(set(q.error_codes) & set(c.get("error_codes") or []))
    return {"candidates": cands, "filter": level_name, "lanes": lane_counts,
            "duplicates_merged": len(fused) - len(unique)}
