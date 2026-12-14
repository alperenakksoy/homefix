# n8n workflows

| File | Webhook | What it does |
|---|---|---|
| `workflows/01-hello.json` | `POST /webhook/hello` | Workshop 1: webhook → edit fields → IF → respond |
| `workflows/04-diagnose-rag.json` | `POST /webhook/diagnose` | **Current.** The RAG pipeline, one node per stage (understand → retrieve → rerank → compress → **one** Groq call → ground) → `DiagnoseResponse` JSON |
| `workflows/05-assembly-identify.json` | `POST /webhook/assembly-identify` | Photo of an IKEA label → article number (one Groq vision call). Used by the Assembly page |
| `workflows/06-plain-llm.json` | `POST /webhook/plain-llm` | The same model **without** retrieval, for the side-by-side comparison on `/architecture#compare` |
| `workflows/02-diagnose-agent.json` | `POST /webhook/diagnose` | Older version: AI Agent with search tools on a local LM Studio model. Same webhook path as 04: keep only one active |
| `workflows/03-list-manuals.json` | `GET /webhook/manuals` | *Superseded* by `GET /manuals` in the Python API (the page uses that now) |

## Run the whole thing (page + n8n)
1. Steps below once, then import and activate **04** (deactivate 02 first: same webhook path).
2. Start the Python API (search, categories, uploads): see the Quick start in the root `README.md`.
3. `cd frontend && cp .env.example .env`, set `VITE_API_MODE=real`, then `npm run dev` → http://localhost:5173.

## Setup (once per machine)
1. `docker compose up -d`, open http://localhost:5678, create the local owner account.
2. **Groq (free):** + → Credential → *Groq* → paste your key from console.groq.com (name it `Groq account`).
   In 04, select it in **Groq Chat Model** and **Read photo (vision LLM)**.
   Models: answer `openai/gpt-oss-20b`, photo `qwen/qwen3.8-27b` (Groq retires models; if a call fails, pick
   another in the node, or in the JSON body of *Read photo*).
   *Local instead (LM Studio):* replace *Groq Chat Model* with an *OpenAI Chat Model* node using an OpenAI
   credential with Base URL `http://host.docker.internal:1234/v1`.
3. Load sample data into Qdrant: `python scripts/seed_sample.py`
4. Import a workflow: ⋯ → **Import from File** → pick the JSON. Select **your** credentials in the nodes
   (credential IDs differ per machine). Then toggle **Active**.
5. The Python API must be running (`uvicorn homefix.api:app --host 0.0.0.0 --port 8000`): every RAG stage is an
   HTTP call to it (`http://host.docker.internal:8000/rag/...`).

## Try it
```bash
curl -X POST http://localhost:5678/webhook/diagnose \
  -H "Content-Type: application/json" \
  -d '{"text": "My Bosch washer shows E18 and there is still water inside"}'
```

## How `04-diagnose-rag` works
```
Webhook {text, appliance_type, memory?, follow_up?, image?}
  → Prepare input → Has photo? ─yes→ Image retrieval (CLIP) → Read photo (vision LLM) ─┐
                               └no──────────────────────────────────────────────────┴→ Collect input
  → 1. Understand query      POST /rag/analyze    rules: error codes, brand, model, appliance (no LLM)
  → Gas mentioned? ─yes→ Gas safety answer (no AI) ─────────────────────────────────────────→ Respond
  → 2. Retrieve (hybrid)     POST /rag/retrieve   BM25 + dense + error-code lane, RRF, filter relaxation
  → 3. Rerank                POST /rag/rerank     cross-encoder relevance, rank fusion
  → 4. Compress context      POST /rag/context    best sentences, 600-token budget, [S1]…[S6], prompt
  → Enough evidence? ─no──────────────────────────────────────────┐   (0 LLM tokens)
                     └yes→ 5. Generate answer (LLM) + Groq Chat Model ─┴→ 6. Ground answer  POST /rag/answer
  → Respond to Webhook
```
- **Click any numbered node → Output** to see what that stage did (candidates with lane ranks, relevance
  scores, the compressed sources, the exact prompt). The `trace` array collects one line per stage; the page
  shows it under "How we got this answer".
- Sticky notes on the canvas explain each stage.
- The LLM's system message (node 5) must equal `SYSTEM_PROMPT` in `src/homefix/rag/answer.py`;
  `python scripts/check_workflows.py` checks it.
- If node 5 fails (rate limit, retired model), node 6 still answers from the manual's own sentences
  (`answer_mode: "extractive"`).
- Pipeline explained for a report: `docs/RAG_PIPELINE.md`.

## How `02-diagnose-agent` works (older version)
```
Webhook {text, appliance_type, memory?, follow_up?, image?}
  → Prepare input → Has photo? ─yes→ Find similar pages (CLIP) → Read photo (Gemma vision: photo + best page) ─┐
                               └no─────────────────────────────────────────────────────────────────────────┴→ Question
  → Gas mentioned? ─yes→ fixed safety answer (no AI)
                   └no─→ Search manuals (pre) → Search forum (pre) → Add search results
                         → AI Agent (Gemma, LM Studio) ──► Build DiagnoseResponse → Respond
                            ├─ search_manuals ──────┐  HTTP → http://host.docker.internal:8000
                            ├─ search_forum ────────┤  (the Python API must be running)
                            └─ search_manual_pages ─┘
```
- The workflow searches **before** the model: small local models answer well from given text but rarely decide to use tools.
- The agent answers in labelled lines (`DIAGNOSIS:` / `STEP:` / `SAFETY:`), parsed into JSON by the Code node.
- Grounding: invented citations dropped; confidence ≤ 0.4 without a manual citation, ≤ 0.5 with only image-matched
  pages, ≤ 0.6 if the manual is another brand (the answer says so).
- Citations: `manual:<manual_id>:p<page>` and `forum:<post_id>`.

## Known limits → next steps
- **Image retrieval uses CLIP:** photo → page works well, text → page is weak. ColPali (`PAGE_EMBEDDER=colpali`) would be better but needs a GPU.
- **Speed (04):** ~2 s of local retrieval + one Groq call. With 02 on LM Studio: ~1 minute per question.
- Nodes 1-4 and 6 fail with "connection refused"? The Python API isn't running on port 8000.
