# Learning Guide

You asked to learn while building. Each section: **concept → where it lives in the code → try it**.

## 1. Embeddings & vector search
Text becomes a list of numbers; similar meaning = nearby numbers. Search = find nearest neighbours.
- Code: `ingestion/embedders.py` (`HashingEmbedder` is a toy you can read in 10 lines).
- Try: embed "machine won't drain" and "water stays in drum" with `bge-m3` (set `TEXT_EMBEDDER=bge-m3`) vs. the hashing embedder. Which one sees they are related? Why?

## 2. Dense vs. sparse (hybrid search)
Dense = meaning. Sparse = exact words. "E18" and "E81" look nearly identical to a dense model.
- Code: `rag/search.py::hybrid_search` (3 lanes + RRF), `vectorstore/collections.py` (`Modifier.IDF`). Full walkthrough: `docs/RAG_PIPELINE.md`.
- Try: query only "E18" with sparse disabled, then enabled.

## 3. Reciprocal Rank Fusion
Merge two ranked lists using only ranks: `score = Σ 1/(k + rank)`. No need to calibrate cosine vs. BM25 scales.
- Try: hand-compute RRF for two 3-item lists on paper, compare with Qdrant's output.

## 4. Late interaction (ColBERT / ColPali)
Instead of one vector per document, keep one per token/patch. Score = for each query token, take its best-matching patch, then sum (MaxSim).
- Code: `V_PAGE` multivector config; `ColPaliEmbedder`.
- Try: draw a 3-token query against 4 patches, compute MaxSim.

## 5. Chunking is a design decision, not a detail
Bad chunks = bad answers regardless of the model.
- Code: `ingestion/chunker.py` + `tests/test_chunker.py` (read the tests first: they are the spec).
- Try: change `max_words`, re-run the tests, add a test for a case you think breaks it.

## 6. Agentic RAG
The LLM *decides* which tools to call (manual search, forum search, ask a clarifying question) instead of a fixed pipeline. n8n's AI Agent node is this loop.
- Phase 2 task: build the agent with 2 retrieval tools and compare it to a fixed pipeline on 10 questions.

## 7. ML in production (course requirement)
Versioned configs, reproducible ingestion (deterministic IDs), tests, an eval set, monitoring. Already started: `config.py`, `store.point_id`, `tests/`.

## Exercises in order
1. `pytest` — all green. Break a chunker rule on purpose, watch which test fails.
2. `python scripts/init_qdrant.py --memory`
3. Read `tests/test_store_roundtrip.py` line by line; explain each assertion to a teammate.
4. Ingest a real manual PDF (needs Docker Qdrant): `docker compose up -d qdrant`, then `scripts/ingest_manual.py`.
5. Install `.[ml]`, set `PAGE_EMBEDDER=colpali`, ingest a short manual, inspect page vector size.
