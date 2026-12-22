# HomeFix 1.0 — Multimodal RAG for Home Appliance Repair

Pick the appliance, describe the problem, add a photo of the error code → get a step-by-step fix where
**every step cites its source**: the **official manual** (text *and* page images) and **real repair
stories** (Reddit, iFixit, YouTube).

- **The guide (PDF, 37 pages): build, run, share, teach, with screenshots, code and n8n diagrams:** `docs/HomeFix_Guide.pdf`
  (rebuild it: `docs/guide/README.md`)
- **How the RAG works (storage, retrieval, where the AI is, chunks vs tokens, results):** `docs/RAG_PIPELINE.md`
- Retrieval evaluation (generated): `docs/EVAL_RESULTS.md`
- **Course mapping (what's done / missing):** `docs/COURSE_MAPPING.md`
- Architecture: `docs/ARCHITECTURE.md` · DB schema: `docs/DB_SCHEMA.md` · API contract: `docs/API_CONTRACT.md`
- **What data to collect:** `docs/DATA_COLLECTION.md` · n8n workflows: `n8n/README.md` · Learning guide: `LEARNING.md`
- Static pitch prototype (no install): `prototype/index.html`

## What it does
| Feature | How |
|---|---|
| **Categories** | Washing machine, TV, Dishwasher, Dryer, Fridge, plus **Others**: create your own category by uploading a PDF manual |
| **Photo understanding** | A vision LLM (Groq `qwen/qwen3.8-27b`) reads the error code, brand and appliance type from the photo |
| **Image retrieval** | CLIP embeds every manual page; the photo finds pages that *look* like it (e.g. the display diagram) |
| **Multimodal answer** | The vision model reads the user's photo **and** the best-matching manual page in one call |
| **Text retrieval** | Hybrid: BM25 + dense (bge-small) + exact error-code lane, fused with RRF (`E:24` = `E-24` = `E24`), then a cross-encoder rerank |
| **Token budget** | Only the relevant sentences of each chunk reach the LLM, packed into 600 tokens: ~80% fewer tokens than whole chunks, so a **free cloud LLM** (Groq) is enough |
| **One LLM call** | n8n workflow 04: each RAG stage is its own node; the LLM only writes the final text. No evidence → no LLM call |
| **Grounding** | Code maps `[S#]` citations to manual pages, drops steps citing nothing real, measures word support, and computes confidence from retrieval scores. LLM down → extractive answer from the manual |
| **Safety** | Any mention of gas / carbon monoxide → fixed evacuation advice, no AI involved |
| **Assembly (IKEA)** | Lost the paper manual? Type the article number from the label (e.g. `002.638.50`), paste a product link or instruction PDF link(s) (for discontinued products), or photograph the label (n8n workflow 05, one vision call). HomeFix fetches the official assembly PDF from the product page on ikea.com, indexes its pages with CLIP, and shows them as a step viewer: *Assemble*, *Take apart* (reverse order, for moving), and *Where am I?* (photo of the half-built piece → the 3 closest pages). IKEA instructions are wordless, so this is image retrieval, not text |
| **Live architecture page** | `http://localhost:5173/architecture` ("How it works" in the app opens it in a new tab). It listens to `GET /rag/events`: every question asked in the app is drawn stage by stage as n8n runs it: search lanes, rerank scores, compressed sources, the one LLM call with its raw output and time, the token ledger |
| **Personal key** | No accounts: data is saved under an anonymous key per browser. The key button in the header shows it; paste it on another browser, phone or computer to see the same history, appliances and furniture there |
| **History** | Every answer is saved: search, reopen, **follow up** ("still not draining") or delete |
| **Memory** | "My appliances" (brand/model) learned from answers or added by hand; passed to the agent as context |
| **More help** | Ready-made Reddit / YouTube / iFixit search links for the exact problem |

## Architecture
```
 Page (React, :5173)  ── Diagnose · History · My appliances
   │ /api/diagnose                         │ /api/{categories,manuals,history,memory}, /pages/*
   ▼                                       ▼
 n8n (:5678) workflow 04-diagnose-rag      Python API (FastAPI, :8000)   src/homefix/rag/
   photo? ─► Image retrieval (CLIP) ─────► ├─ /search_images   CLIP: photo/text → manual pages
          └► vision LLM: photo + top page  │
   1. Understand query ──────────────────► ├─ /rag/analyze     rules: codes, brand, model, appliance
   gas? ─► fixed safety answer (no AI)     │
   2. Retrieve (hybrid) ─────────────────► ├─ /rag/retrieve    BM25 + dense + error-code lane, RRF
   3. Rerank ────────────────────────────► ├─ /rag/rerank      cross-encoder relevance
   4. Compress context ──────────────────► ├─ /rag/context     best sentences, 600-token budget, [S#]
   enough evidence? ─no─┐                  │
   5. Generate (Groq, 1 call)              │
   6. Ground answer ◄───┴────────────────► ├─ /rag/answer      citations, support, confidence
                                           └─ /manuals, /categories, /history, /memory, /pages/*
                                                 │
     Qdrant (:6333): manuals_v2 (chunks) · forum_v2 · manual_pages (CLIP)
     SQLite: data/homefix.db (history + appliances, anonymous id per browser)
```

## Run it (after the one-time setup below)
```bash
./homefix.sh start      # Docker (Qdrant + n8n), API :8000, page :5173 in the background
./homefix.sh status     # checks every part, including n8n workflows 04/05
./homefix.sh share      # temporary public link for teammates (Cloudflare)
./homefix.sh stop       # (restart after code changes; logs to follow the logs)
./homefix.sh workflows  # after editing n8n/workflows/*.json: load + publish them in n8n
```
Exact tested versions: `requirements.lock` (Python) and the pinned images in `docker-compose.yml`.

## Quick start (everything, locally)
Requires Docker Desktop, Python ≥ 3.9, Node ≥ 18, and a free **Groq** API key (console.groq.com).
Retrieval, reranking and compression run locally on CPU; only the final answer (and reading a photo) uses Groq.

```bash
# 1. Python + tests
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,api,vision]"
pytest                                        # offline, in-memory Qdrant

# 2. Databases + n8n
docker compose up -d                          # Qdrant :6333, n8n :5678

# 3. Data (first time only; downloads PDFs + CLIP, bge-small, BM25 and reranker models, ~500 MB)
python scripts/ingest_catalog.py              # download + index the manuals (token-sized chunks, BM25 + dense)
python scripts/seed_sample.py                 # community posts/videos (data/community/*.json)
python scripts/index_page_images.py           # CLIP vectors of every manual page
python scripts/eval_rag.py                    # retrieval evaluation -> docs/EVAL_RESULTS.md
python scripts/eval_photos.py                 # photos through the real workflow -> docs/EVAL_PHOTOS.md
.venv-eval/bin/python scripts/eval_ragas.py   # answers, judged with RAGAS -> docs/EVAL_RAGAS.md (setup: top of the file)
# after changing chunking/embedders: python scripts/reindex.py --recreate   (~15 min, from the local PDFs)

# 4. API (keep running)
uvicorn homefix.api:app --host 0.0.0.0 --port 8000 --reload --reload-dir src --timeout-graceful-shutdown 3

# 5. Page (keep running)
cd frontend && cp .env.example .env           # set VITE_API_MODE=real
npm install && npm run dev                    # http://localhost:5173
```
**n8n (once):** open http://localhost:5678 → add a *Groq* credential (your API key) → import
`n8n/workflows/04-diagnose-rag.json` → select the credential in *Groq Chat Model* and *Read photo (vision LLM)* →
deactivate `02` (same webhook path) → activate `04`. Details: `n8n/README.md`.

Before importing an edited workflow: `python scripts/check_workflows.py` (syntax-checks every Code node and checks
the LLM system prompt matches `homefix.rag.answer.SYSTEM_PROMPT`).

## Share it with teammates (temporary public link)
Everything (page, API, n8n, pages) goes through the Vite server on :5173, so one tunnel shares it all:
```bash
brew install cloudflared
cloudflared tunnel --url http://localhost:5173      # prints https://<random>.trycloudflare.com
```
Your laptop must stay on with everything running; the link changes on every restart. Anyone with the link uses
your Groq quota and can upload manuals, so share it only with the group and stop it (Ctrl+C) after the demo.
The live architecture page falls back from streaming to 1-second polling when a tunnel buffers the stream.

## Layout
```
src/homefix/
  api.py          FastAPI: the RAG stages (/rag/*), image search, categories, manuals/upload, history, memory, pages
  rag/            query.py (1 understand)  search.py (2 hybrid + RRF)  rerank.py (3)  context.py (4 compress)  answer.py (6 ground)
  tokens.py       token counting (tiktoken cl100k as a proxy)
  vision.py       CLIP image retrieval (fastembed, CPU)
  memory.py       SQLite history + remembered appliances
  ingestion/      pdf_renderer.py  chunker.py (sentence/token chunks, error codes)  embedders.py (bge-small, BM25)  pipeline.py
  vectorstore/    collections.py (schema)  store.py (writes)
scripts/          ingest_catalog.py  reindex.py  eval_rag.py  eval_photos.py  eval_ragas.py  index_page_images.py  seed_sample.py  check_workflows.py  init_qdrant.py
n8n/workflows/    01-hello (workshop)  02-diagnose-agent (older agent version)  03-list-manuals (superseded)  04-diagnose-rag (current)  05-assembly-identify  06-plain-llm (comparison without RAG)
data/eval/        queries.json (retrieval eval set)  references.json (reference answers for RAGAS)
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
- **Speed:** ~2 s for retrieval + rerank + compression on a laptop CPU, plus one Groq call (~1-3 s).
  The first question after starting the API is slower (models load).
- **Free-tier limits:** one LLM call per question with 260-640 input tokens; a photo adds one vision call.
  Groq retires models: if a call fails, the answer falls back to the manual's own sentences (the trace says so);
  pick another model in *Groq Chat Model*.
- **Evaluation is small** (19 questions, thresholds tuned on the same set): see `docs/RAG_PIPELINE.md` → Caveats.
- **PDF tables** are extracted imperfectly for some manuals, which hurts plain-language questions.
- **CLIP is weak at text → page** ("filter diagram" may find a dimensions drawing); photo → page works well.
  ColPali would fix this but needs a GPU (`PAGE_EMBEDDER=colpali`).
- No accounts: history/memory are per browser (anonymous id) and stored locally.

## Roadmap
1. ✅ Phase 1: architecture, ingestion, schema, prototype
2. ✅ Phase 2: n8n agent, photo reading, image + text retrieval, grounded answers, UI with history/memory
3. Phase 3: fine-tune a small VLM (Infinity-MM subset, LoRA) vs. baseline; API into Docker; latency/cost logging
4. Phase 4: evaluation set (text-only vs image vs hybrid retrieval, recall@k), peer review, written reflection
