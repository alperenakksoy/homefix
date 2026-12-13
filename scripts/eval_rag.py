"""Measure the RAG pipeline: does each stage earn its place? (needs Qdrant + both indexes)

    python scripts/eval_rag.py                # prints tables; writes docs/EVAL_RESULTS.md
    python scripts/eval_rag.py --no-write

Ablation, one row per configuration (each adds ONE thing to the previous row):
  v1 baseline      old index (220-word chunks), hashing-BM25 + error-code first, no rerank
  v2 BM25          new index (200-token sentence chunks), real BM25 (stemming, stopwords)
  v2 dense         new index, bge-small only (meaning, no exact words)
  v2 hybrid        BM25 + dense fused with RRF
  v2 hybrid+code   + the exact error-code lane
  v2 full          + cross-encoder rank fused with retrieval rank   <- what the API runs

Metrics (page level; a hit on any sibling-manual copy counts):
  Hit@1, Hit@3   is a gold page the top result / in the top 3?
  MRR@10         1/rank of the first gold page (0 if not in the top 10)
Then, for the full pipeline: tokens sent to the LLM vs. naive top-5 whole chunks,
whether the compressed context still contains a gold page ("context hit"),
and whether out-of-scope questions are correctly stopped before the LLM.
"""
import json
import re
import statistics
import sys
import time
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from qdrant_client import QdrantClient

from homefix.config import get_settings
from homefix.rag.context import build_context
from homefix.rag.query import analyze
from homefix.rag.rerank import rerank
from homefix.rag.search import hybrid_search

CONFIGS = [  # name, settings overrides, lanes, rerank?
    ("v1 baseline", {"manuals_collection": "manuals", "forum_collection": "forum_posts", "sparse_encoder": "hashing",
                     "text_embedder": "hashing", "text_dim": 1024},
     ("bm25", "code"), False),
    ("v2 BM25", {}, ("bm25",), False),
    ("v2 dense", {}, ("dense",), False),
    ("v2 hybrid (RRF)", {}, ("bm25", "dense"), False),
    ("v2 hybrid + code lane", {}, ("bm25", "dense", "code"), False),
    ("v2 full (+ rerank fusion)", {}, ("bm25", "dense", "code"), True),
]


def all_chunks(client, coll):
    pts, off = [], None
    while True:
        r, off = client.scroll(coll, limit=1000, offset=off,
                               with_payload=["manual_id", "page_no", "text", "error_codes", "appliance_type"])
        pts += [p.payload for p in r]
        if off is None:
            return pts


def gold_pages(q, chunks):
    out = set()
    for c in chunks:
        if q.get("category") and c.get("appliance_type") != q["category"]:
            continue
        if q.get("gold_codes") and set(q["gold_codes"]) & set(c.get("error_codes") or []):
            out.add(f"manual:{c['manual_id']}:p{c['page_no']}")
        if q.get("gold_regex") and re.search(q["gold_regex"], c.get("text") or "", re.I):
            out.add(f"manual:{c['manual_id']}:p{c['page_no']}")
    return out


def cites(c):
    return {c["cite"], *(c.get("also_in") or [])}


def rank_of_first_hit(ranked, gold, n=10):
    pages = []                     # rank by unique PAGE, like a user reading results
    for c in ranked:
        key = frozenset(cites(c))
        if key not in pages:
            pages.append(key)
    for i, p in enumerate(pages[:n]):
        if p & gold:
            return i + 1
    return None


def main(write: bool):
    base = get_settings()
    client = QdrantClient(url=base.qdrant_url, api_key=base.qdrant_api_key or None, check_compatibility=False)
    queries = json.loads((ROOT / "data/eval/queries.json").read_text())["queries"]
    pos = [q for q in queries if not q.get("negative")]
    neg = [q for q in queries if q.get("negative")]
    chunks = {}

    rows, per_query = [], {}
    existing = {c.name for c in client.get_collections().collections}
    configs = [c for c in CONFIGS if replace(base, **c[1]).manuals_collection in existing]
    for name, over, lanes, use_rerank in configs:     # (v1 baseline is skipped if that index doesn't exist)
        s = replace(base, **over)
        if s.manuals_collection not in chunks:
            chunks[s.manuals_collection] = all_chunks(client, s.manuals_collection)
        ranks, t0 = [], time.time()
        for q in pos:
            gold = gold_pages(q, chunks[s.manuals_collection])
            qq = analyze(q["text"], q.get("category"))
            cands = hybrid_search(client, s, qq, "manual", k=20, lanes=lanes)["candidates"]
            if use_rerank:
                cands = rerank(qq, cands, s.reranker)
            r = rank_of_first_hit(cands, gold) if gold else None
            ranks.append(r)
            per_query.setdefault(q["id"], {})[name] = r
        n = len(ranks)
        rows.append((name, sum(r == 1 for r in ranks) / n, sum(bool(r) and r <= 3 for r in ranks) / n,
                     sum(1 / r for r in ranks if r) / n, (time.time() - t0) / n))

    # End-to-end on the full pipeline: tokens, context hits, gate
    s = base
    tok, naive, ctx_hit, rel_pos = [], [], [], []
    for q in pos:
        qq = analyze(q["text"], q.get("category"))
        man = rerank(qq, hybrid_search(client, s, qq, "manual")["candidates"], s.reranker)
        forum = rerank(qq, hybrid_search(client, s, qq, "forum", k=5)["candidates"], s.reranker)
        ctx = build_context(qq, man, forum, s.context_tokens, s.reranker)
        gold = gold_pages(q, chunks[s.manuals_collection])
        tok.append(ctx["tokens"]["context"])
        naive.append(ctx["tokens"]["naive_top5_chunks"])
        ctx_hit.append(any(cites(x) & gold for x in ctx["sources"]))
        rel_pos.append(max([c["relevance"] for c in man] or [0]))
        per_query[q["id"]]["context tokens"] = ctx["tokens"]["context"]
        per_query[q["id"]]["context hit"] = ctx_hit[-1]
    gate, rel_neg = [], []
    for q in neg:
        qq = analyze(q["text"], q.get("category"))
        man = rerank(qq, hybrid_search(client, s, qq, "manual")["candidates"], s.reranker)
        forum = rerank(qq, hybrid_search(client, s, qq, "forum", k=5)["candidates"], s.reranker)
        ctx = build_context(qq, man, forum, s.context_tokens, s.reranker)
        gate.append(not ctx["enough_evidence"])
        rel_neg.append(max([c["relevance"] for c in man] or [0]))
        per_query[q["id"]] = {"stopped before LLM": gate[-1], "best relevance": round(rel_neg[-1], 3)}

    lines = ["| Configuration | Hit@1 | Hit@3 | MRR@10 | s/query |", "|---|---|---|---|---|"]
    lines += [f"| {n} | {h1:.0%} | {h3:.0%} | {mrr:.2f} | {t:.2f} |" for n, h1, h3, mrr, t in rows]
    summary = [
        f"- Questions: {len(pos)} answerable ({sum(q['id'].startswith('c') for q in pos)} by error code, "
        f"{sum(not q['id'].startswith('c') for q in pos)} in plain words) + {len(neg)} out of scope.",
        f"- Tokens sent to the LLM (context): median **{statistics.median(tok):.0f}**, max {max(tok)} "
        f"(budget {s.context_tokens}) vs. median **{statistics.median(naive):.0f}** for top-5 whole chunks "
        f"→ **{100 * (1 - sum(tok) / sum(naive)):.0f}% fewer tokens**.",
        f"- Compressed context still contains a gold page: **{sum(ctx_hit)}/{len(ctx_hit)}** questions.",
        f"- Out-of-scope questions stopped before the LLM (0 tokens): **{sum(gate)}/{len(gate)}**.",
        f"- Best rerank relevance: answerable median {statistics.median(rel_pos):.2f} (min {min(rel_pos):.2f}); "
        f"out-of-scope max {max(rel_neg):.2f}. MIN_RELEVANCE must sit between these.",
    ]
    detail = ["| Query | " + " | ".join(n for n, *_ in configs) + " | context tokens | context hit |",
              "|---|" + "---|" * (len(configs) + 2)]
    for q in pos:
        d = per_query[q["id"]]
        detail.append(f"| {q['id']}: {q['text']} | " + " | ".join(str(d.get(n) or "–") for n, *_ in configs)
                      + f" | {d['context tokens']} | {'yes' if d['context hit'] else 'no'} |")
    for q in neg:
        d = per_query[q["id"]]
        detail.append(f"| {q['id']}: {q['text']} | " + " | ".join("" for _ in configs)
                      + f" | stopped: {'yes' if d['stopped before LLM'] else 'NO'} | rel {d['best relevance']} |")

    out = "\n".join(lines + [""] + summary + ["", "Rank of the first gold page per question (– = not in top 10):", ""] + detail)
    print(out)
    if write:
        (ROOT / "docs/EVAL_RESULTS.md").write_text(
            "# Retrieval evaluation (generated by `scripts/eval_rag.py`)\n\n"
            "Eval set: `data/eval/queries.json` (gold pages computed from error-code payloads or the wording "
            "of the troubleshooting entry, see the file). Re-run after any change to chunking, retrieval or "
            "thresholds.\n\n" + out + "\n")


if __name__ == "__main__":
    main("--no-write" not in sys.argv)
