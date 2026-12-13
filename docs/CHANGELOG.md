# Changelog

## 1.0.0 — 2026-12-14
First complete release (branch `feature/multimodal-agent`).

**RAG pipeline**
- Six stages with one LLM call: query understanding (rules), hybrid retrieval (BM25 + bge-small + exact
  error-code lane, RRF), cross-encoder rerank (rank fusion, relevance gate), context compression (code window /
  contextual best sentences, 600-token budget), Groq generation, grounding (citations, word support, confidence).
- Fix: a question that is only an error code ("E:21-30") found nothing: the code lane ranked its matches by
  keywords, and "E21" shares no keyword with a manual printing "E:21-30". It now ranks by meaning, and the
  keyword query also carries the split spelling ("E 21"). Two code-only questions added to the evaluation.
- Evaluation: 21 answerable + 4 out-of-scope questions; 100% Hit@1, 21/21 context hits, ~80% fewer tokens.

**Features**
- Diagnose with live suggestions and coverage warnings; History; My appliances; personal key (same data on any device).
- Assembly: IKEA instructions by article number, product link, instruction PDF links or label photo; Assemble /
  Take apart; "Where am I?" photo matching; My furniture; product facts and care documents answerable in the chat.
  Viewer shown as soon as pages are rendered (FAXÄLVEN: 6 s instead of 42 s), indexing continues in the background.
- Live architecture page (/architecture), several users at once.

**Mobile**
- Tab bar, bottom-sheet key menu, 16 px inputs (no iOS zoom), ~40 px tap targets, safe areas, home-screen icon
  and manifest, small JPEG thumbnails in the viewer (~15x less data).

**Operations**
- `./homefix.sh` start / status / share / restart / stop / logs.
- Pinned Docker images (Qdrant v1.20.2, n8n 2.48.6), `requirements.lock`, version 1.0.0 in `/health`.
- Limits for shared links: PDFs ≤ 50 MB; per visitor 5 uploads and 10 new IKEA fetches per 10 minutes.

**Docs**
- `docs/HomeFix_Guide.pdf` (build, run, share, teach) and its generator in `docs/guide/`.
