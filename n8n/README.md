# n8n workflows

| File | Webhook | What it does |
|---|---|---|
| `workflows/01-hello.json` | `POST /webhook/hello` | Workshop 1: webhook → edit fields → IF → respond |
| `workflows/02-diagnose-agent.json` | `POST /webhook/diagnose` | Image search (CLIP) + photo reading + search + AI Agent, all on a **local LM Studio model** (Gemma 4 E2B) → `DiagnoseResponse` JSON |
| `workflows/03-list-manuals.json` | `GET /webhook/manuals` | *Superseded* by `GET /manuals` in the Python API (the page uses that now) |

## Run the whole thing (page + n8n)
1. Steps below once, then import and activate **02**.
2. Start the Python API (search, categories, uploads): see the Quick start in the root `README.md`.
3. `cd frontend && cp .env.example .env`, set `VITE_API_MODE=real`, then `npm run dev` → http://localhost:5173.

## Setup (once per machine)
1. `docker compose up -d`, open http://localhost:5678, create the local owner account.
2. **LM Studio:** load `google/gemma-4-e2b` (or another vision + tool-use model) and run `lms server start --port 1234`.
   In n8n: + → Credential → *OpenAI* → name `LM Studio (local)`, API key `lm-studio`, Base URL
   `http://host.docker.internal:1234/v1`. (To use another model, change it in *LM Studio Chat Model* and in the
   body of *Read photo (Gemma vision)*.)
3. Load sample data into Qdrant: `python scripts/seed_sample.py`
4. Import a workflow: ⋯ → **Import from File** → pick the JSON. In `02`, open *LM Studio Chat Model* and
   select **your** LM Studio credential (credential IDs differ per machine). Then toggle **Active**.

## Try it
```bash
curl -X POST http://localhost:5678/webhook/diagnose \
  -H "Content-Type: application/json" \
  -d '{"text": "My Bosch washer shows E18 and there is still water inside"}'
```

## How `02-diagnose-agent` works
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

## Known limits (v1) → next steps
- **Keyword search (BM25), not semantic.** With `TEXT_EMBEDDER=bge-m3` + re-ingest, `/search` fuses dense + sparse automatically.
- **Image retrieval uses CLIP:** photo → page works well, text → page is weak. ColPali (`PAGE_EMBEDDER=colpali`) would be better but needs a GPU.
- **Speed:** ~1 minute per question on a laptop; thinking is off (`reasoning_effort: none` in *Extra Body*).
- Is LM Studio's server running? `lms server status` (n8n reaches it via `host.docker.internal:1234`).
