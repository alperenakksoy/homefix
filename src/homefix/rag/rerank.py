"""Stage 3 - Re-ranking with a cross-encoder.

Retrieval (stage 2) is a cheap, recall-oriented first pass: it compares a query
vector with precomputed chunk vectors, never reading both texts together. A
CROSS-ENCODER (ms-marco-MiniLM-L-6, 22M params, CPU) reads "question + chunk"
as ONE input and outputs a relevance score: more precise per pair, too slow for
the whole collection, fine for 20 candidates.

    relevance = sigmoid(cross_encoder_logit)                       0..1
    order     = RRF(retrieval rank, cross-encoder rank)            1/(60+r1) + 1/(60+r2)

What the evaluation showed (docs/EVAL_RESULTS.md): ordering by the cross-encoder
ALONE lowered Hit@1 from 95% to 79%. It was trained on web search (MS MARCO),
not appliance manuals, and it can't tell E:21 from E:32. Fusing its rank with
the retrieval rank keeps the best of both. Its strongest use is as a GATE:
answerable questions scored >= 0.49, out-of-scope ones <= 0.07, so chunks below
MIN_RELEVANCE are not evidence, and if nothing passes we don't call the LLM.
"""
from __future__ import annotations

import math
import re
from functools import lru_cache
from typing import List, Optional

from homefix.rag.query import Query
from homefix.rag.search import RRF_K

MIN_RELEVANCE = 0.20          # between out-of-scope (<= 0.07) and answerable (>= 0.49), see scripts/eval_rag.py
CE_MODEL = "Xenova/ms-marco-MiniLM-L-6-v2"


@lru_cache(maxsize=1)
def _cross_encoder():
    from fastembed.rerank.cross_encoder import TextCrossEncoder
    return TextCrossEncoder(CE_MODEL)


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, x))))


_WORD = re.compile(r"[a-z0-9]+")


def lexical_scores(query: str, docs: List[str]) -> List[float]:
    """Offline fallback: share of query words found in the doc (0..1)."""
    qw = {w for w in _WORD.findall(query.lower()) if len(w) > 2}
    if not qw:
        return [0.0] * len(docs)
    return [len(qw & set(_WORD.findall(d.lower()))) / len(qw) for d in docs]


def relevance_scores(query: str, docs: List[str], method: str = "cross-encoder") -> List[float]:
    """0..1 relevance of each doc to the query (also used for single sentences in stage 4)."""
    if not docs:
        return []
    if method == "cross-encoder":
        logits = list(_cross_encoder().rerank(query, docs, batch_size=32))
        return [_sigmoid(float(x)) for x in logits]
    return lexical_scores(query, docs)


def rerank_query_text(q: Query) -> str:
    codes = f" error {' '.join(q.error_codes)}" if q.error_codes else ""
    return f"{q.appliance_type or ''} {q.semantic_text}{codes}".strip()


def doc_text(c: dict, max_words: int = 220) -> str:
    """Section heading + text (titles + accepted answer for community posts)."""
    if c.get("source") == "forum":
        body = " ".join(filter(None, [c.get("title"), c.get("body"), c.get("accepted_answer")]))
        head = ""
    else:
        body = c.get("text") or ""
        sp = c.get("section_path") or []
        head = " > ".join(p.strip() for p in (sp[-2:] if isinstance(sp, list) else [str(sp)]) if p.strip())
    words = body.split()
    return (f"{head}: " if head else "") + " ".join(words[:max_words])


def rerank(q: Query, cands: List[dict], method: str = "cross-encoder", top_n: Optional[int] = None) -> List[dict]:
    """cands must arrive in retrieval order (stage 2 output)."""
    rel = relevance_scores(rerank_query_text(q), [doc_text(c) for c in cands], method)
    by_rel = sorted(range(len(cands)), key=lambda i: -rel[i])
    ce_rank = {i: r for r, i in enumerate(by_rel)}
    for i, (c, r) in enumerate(zip(cands, rel)):
        c["relevance"] = round(r, 4)
        c["retrieval_rank"], c["rerank_rank"] = i + 1, ce_rank[i] + 1
        c["score"] = round(1 / (RRF_K + i + 1) + 1 / (RRF_K + ce_rank[i] + 1), 5)
    ranked = sorted(cands, key=lambda c: -c["score"])
    return ranked[:top_n] if top_n else ranked
