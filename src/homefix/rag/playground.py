""""Break the RAG": the same pipeline with parts switched off, to see what each part is for.

Nothing here is a simulation: it calls the production functions of stages 1-4 with fewer lanes,
without the reranker, or without compression. No LLM call is made (the page shows how many tokens
WOULD be sent), so it can be played with freely on the free tier.
"""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass
from typing import Optional

from homefix.rag.context import NAIVE_TOP_K, build_context
from homefix.rag.gold import cites, rank_of_first_hit
from homefix.rag.query import Query
from homefix.rag.rerank import doc_text, rerank
from homefix.rag.search import hybrid_search
from homefix.tokens import count_tokens


@dataclass(frozen=True)
class Switches:
    bm25: bool = True
    dense: bool = True
    code: bool = True
    rerank: bool = True
    compress: bool = True

    @property
    def lanes(self) -> tuple:
        return tuple(name for name in ("bm25", "dense", "code") if getattr(self, name))


def run(client, s, q: Query, sw: Switches, gold: Optional[set] = None) -> dict:
    """gold: the correct pages when they are known (evaluation questions); None for free text."""
    t0 = time.perf_counter()
    man = hybrid_search(client, s, q, "manual", k=20, lanes=sw.lanes)
    forum = hybrid_search(client, s, q, "forum", k=5, lanes=sw.lanes)["candidates"]
    cands = man["candidates"]
    if sw.rerank:
        cands, forum = rerank(q, cands, s.reranker), rerank(q, forum, s.reranker)
    else:
        # No reranker = no relevance score, so nothing can be rejected as "not evidence":
        # retrieval order stands and every candidate passes the gate.
        for c in cands + forum:
            c["relevance"], c["score"] = 1.0, c["rrf"]

    if sw.compress:
        ctx = build_context(q, cands, forum if sw.rerank else [], s.context_tokens, s.reranker)
        tokens, calls_llm = ctx["tokens"]["context"], ctx["enough_evidence"]
        sent, texts = ctx["sources"], [x["passage"] for x in ctx["sources"]]
    else:
        # The usual beginner setup: paste the top 5 chunks whole. The gate still needs the reranker.
        sent = cands[:NAIVE_TOP_K]
        texts = [doc_text(c, 10_000) for c in sent]
        tokens = sum(count_tokens(t) for t in texts)
        calls_llm = bool(sent) and (not sw.rerank or
                                    build_context(q, cands, forum, s.context_tokens, s.reranker)["enough_evidence"])
    if not calls_llm:
        tokens = 0

    def row(c: dict, i: int) -> dict:
        return {"rank": i + 1, "cite": c["cite"], "brand": c.get("brand"), "model": c.get("model"),
                "page_no": c.get("page_no"), "text": " ".join((c.get("text") or "").split())[:220], "lanes": c["lanes"],
                "relevance": c.get("relevance") if sw.rerank else None, "exact_code": c.get("exact_code", False),
                "correct": bool(cites(c) & gold) if gold else None}

    return {"switches": asdict(sw), "filter": man["filter"], "lanes": man["lanes"],
            "results": [row(c, i) for i, c in enumerate(cands[:5])],
            "gold_rank": rank_of_first_hit(cands, gold) if gold else None,
            "context_has_gold": any(cites(x) & gold for x in sent) if gold and calls_llm else None,
            "tokens": tokens, "calls_llm": calls_llm, "sent_passages": len(sent) if calls_llm else 0,
            "ms": round((time.perf_counter() - t0) * 1000)}
