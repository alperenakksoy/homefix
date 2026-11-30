# HomeFix — Multimodal RAG for Home Appliance Repair

Pick the appliance, describe the problem, add a photo of the error code → get a step-by-step fix where
**every step cites its source**: the **official manual** (text *and* page images) and **real repair
stories** (Reddit, iFixit, YouTube).

- **Course mapping (what's done / missing):** `docs/COURSE_MAPPING.md`
- Architecture: `docs/ARCHITECTURE.md` · DB schema: `docs/DB_SCHEMA.md` · API contract: `docs/API_CONTRACT.md`
- **What data to collect:** `docs/DATA_COLLECTION.md` · n8n workflows: `n8n/README.md` · Learning guide: `LEARNING.md`
- Static pitch prototype (no install): `prototype/index.html`

## What it does
| Feature | How |
|---|---|
| **Categories** | Washing machine, TV, Dishwasher, Dryer, Fridge, plus **Others**: create your own category by uploading a PDF manual |
| **Photo understanding** | Gemma 4 (local, LM Studio) reads the error code, brand and appliance type from the photo |
| **Image retrieval** | CLIP embeds every manual page; the photo finds pages that *look* like it (e.g. the display diagram) |
| **Multimodal answer** | The vision model reads the user's photo **and** the best-matching manual page in one call |
| **Text retrieval** | BM25 over manual chunks + community posts, exact error-code matches first (`E:24` = `E-24` = `E24`) |
| **Agent** | Gemma 4 E2B (local, LM Studio) in n8n. The workflow searches manuals + community first and puts the results in the prompt; the agent can call 3 tools for more: `search_manuals`, `search_forum`, `search_manual_pages` |
| **Grounding** | Invented citations are dropped; confidence capped at 0.4 without a manual citation, 0.5 if only image-matched pages, 0.6 if the manual is another brand |
| **Safety** | Any mention of gas / carbon monoxide → fixed evacuation advice, no AI involved |
| **History** | Every answer is saved: search, reopen, **follow up** ("still not draining") or delete |
| **Memory** | "My appliances" (brand/model) learned from answers or added by hand; passed to the agent as context |
| **More help** | Ready-made Reddit / YouTube / iFixit search links for the exact problem |

## Architecture
```
 Page (React, :5173)  ── Diagnose · History · My appliances
   │ /api/diagnose                         │ /api/{categories,manuals,history,memory}, /pages/*
   ▼                                       ▼
 n8n (:5678) workflow 02-diagnose-agent    Python API (FastAPI, :8000)
   photo? ─► /search_images (CLIP) ──────► ├─ /search          BM25 + error-code boost
          └► Gemma vision: photo + top page├─ /search_images   CLIP: photo/text → manual pages
   gas?   ─► fixed safety answer           ├─ /manuals         list + PDF upload (indexed on upload)
   search first ─► AI Agent (Gemma) ─────► ├─ /categories, /history, /memory
   └► Build response (citations, evidence) └─ /pages/*         rendered manual pages
                                                 │
                         Qdrant (:6333): manuals (text chunks) · manual_pages (CLIP) · forum_posts
                         SQLite: data/homefix.db (history + appliances, anonymous id per browser)
```

## Quick start (everything, locally)
Requires Docker Desktop, Python ≥ 3.9, Node ≥ 18, and **LM Studio** with `google/gemma-4-e2b` downloaded (any vision + tool-use model works).
Everything runs on your machine: no API keys, no rate limits.

```bash
# 1. Python + tests
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,api,vision]"
pytest                                        # offline, in-memory Qdrant

# 2. Databases + n8n
docker compose up -d                          # Qdrant :6333, n8n :5678

# 3. Data (first time only; downloads PDFs + ~350 MB CLIP model)
python scripts/ingest_catalog.py              # download + index the manuals in data/manuals_catalog.json
python scripts/seed_sample.py                 # community posts/videos (data/community/*.json)
python scripts/index_page_images.py           # CLIP vectors of every manual page

# 4. Local model (keep running): load the model in LM Studio, then
lms server start --port 1234                  # OpenAI-compatible API on localhost:1234

# 5. API (keep running)
uvicorn homefix.api:app --host 0.0.0.0 --port 8000 --reload --reload-dir src

# 6. Page (keep running)
cd frontend && cp .env.example .env           # set VITE_API_MODE=real
npm install && npm run dev                    # http://localhost:5173
```
**n8n (once):** open http://localhost:5678 → add an *OpenAI* credential named `LM Studio (local)` with
API key `lm-studio` (any text) and Base URL `http://host.docker.internal:1234/v1` → import
`n8n/workflows/02-diagnose-agent.json` → select that credential in *LM Studio Chat Model* → activate.
Details: `n8n/README.md`.

Before importing an edited workflow: `python scripts/check_workflows.py` (syntax-checks every Code node).

## Layout
```
src/homefix/
  api.py          FastAPI: search, image search, categories, manuals/upload, history, memory, page images
  vision.py       CLIP image retrieval (fastembed, CPU)
  memory.py       SQLite history + remembered appliances
  ingestion/      pdf_renderer.py  chunker.py (error codes)  embedders.py (BM25 sparse)  pipeline.py (English-page filter)
  vectorstore/    collections.py (schema)  store.py (writes)
  retrieval/      router.py (hybrid search, used by tests)
scripts/          ingest_catalog.py  index_page_images.py  seed_sample.py  check_workflows.py  init_qdrant.py
n8n/workflows/    01-hello (workshop)  02-diagnose-agent (the agent)  03-list-manuals (superseded)
frontend/src/     App.tsx  api/ (types = contract, client, mock)  components/
data/             manuals_catalog.json  community/ (your collected posts)  sample/
                  manuals/ pages/ homefix.db  ← local only, gitignored (copyright + size)
```

## Data
- **Manuals:** 19 official/retailer-hosted PDFs listed in `data/manuals_catalog.json` (Bosch, Midea, Electrolux,
  Samsung, Hisense, LG; dishwashers, washers, fridges, TVs, dryers). The PDFs are *not* in git: the script downloads them.
  Add more on the page (*+ Add a manual*) or in the catalog.
- **Community fixes:** only 3 sample posts so far. Collect real ones: see `docs/DATA_COLLECTION.md`.

## Known limits
- **Speed:** a question takes ~1 minute on a laptop CPU/GPU (photo + answer). Gemma's "thinking" is switched off
  (`reasoning_effort: none`), which made it ~8× faster.
- **Small model (2B):** good at answering from given text, weak at deciding to use tools, which is why the workflow
  searches *before* calling the model. A bigger model in LM Studio = better answers, slower.
- **CLIP is weak at text → page** ("filter diagram" may find a dimensions drawing); photo → page works well.
  ColPali would fix this but needs a GPU (`PAGE_EMBEDDER=colpali`).
- Text search is keyword (BM25), not semantic. Set `TEXT_EMBEDDER=bge-m3` and re-ingest for hybrid dense + sparse.
- No accounts: history/memory are per browser (anonymous id) and stored locally.

## Roadmap
1. ✅ Phase 1: architecture, ingestion, schema, prototype
2. ✅ Phase 2: n8n agent, photo reading, image + text retrieval, grounded answers, UI with history/memory
3. Phase 3: fine-tune a small VLM (Infinity-MM subset, LoRA) vs. baseline; API into Docker; latency/cost logging
4. Phase 4: evaluation set (text-only vs image vs hybrid retrieval, recall@k), peer review, written reflection
