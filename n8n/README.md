# n8n workflows

| File | Webhook | What it does |
|---|---|---|
| `workflows/01-hello.json` | `POST /webhook/hello` | Workshop 1: webhook → edit fields → IF → respond |
| `workflows/02-diagnose-agent.json` | `POST /webhook/diagnose` | Photo reading (Qwen vision) + AI Agent (Groq gpt-oss) with `search_manuals` / `search_forum` tools → `DiagnoseResponse` JSON |
| `workflows/03-list-manuals.json` | `GET /webhook/manuals` | *Superseded* by `GET /manuals` in the Python API (the page uses that now) |

## Run the whole thing (page + n8n)
1. Steps below once, then import and activate **02**. In *Read photo (Qwen vision)* also select your Groq credential.
2. Start the Python API (search, categories, uploads): see the Quick start in the root `README.md`.
3. `cd frontend && cp .env.example .env`, set `VITE_API_MODE=real`, then `npm run dev` → http://localhost:5173.

## Setup (once per machine)
1. `docker compose up -d`, open http://localhost:5678, create the local owner account.
2. **Groq credential:** + → Credential → *Groq account* → paste your key from console.groq.com.
   The key stays in n8n's encrypted store. Never put it in this repo.
3. Load sample data into Qdrant: `python scripts/seed_sample.py`
4. Import a workflow: ⋯ → **Import from File** → pick the JSON. In `02`, open *Groq Chat Model* and
   select **your** Groq credential (credential IDs differ per machine). Then toggle **Active**.

## Try it
```bash
curl -X POST http://localhost:5678/webhook/diagnose \
  -H "Content-Type: application/json" \
  -d '{"text": "My Bosch washer shows E18 and there is still water inside"}'
```

## How `02-diagnose-agent` works
```
Webhook {text, appliance_type, image?}
  → Prepare input → Has photo? ─yes→ Read photo (Qwen vision, Groq) ─┐
                               └no──────────────────────────────────┴→ Question
  → Gas mentioned? ─yes→ fixed safety answer (no AI)
                   └no─→ AI Agent (gpt-oss-120b) ──► Build DiagnoseResponse → Respond
                          ├─ search_manuals ─┐  HTTP → http://host.docker.internal:8000/search
                          └─ search_forum  ──┘  (the Python API must be running)
```
- The photo reader returns `{error_code, brand, model, appliance_type, description}`; it's appended to the
  question as `[From the user's photo: ...]`. The category picked on the page is appended too.
- The Code node builds evidence from the agent's **actual tool calls**, drops invented citations,
  caps confidence at 0.4 without a manual citation, and adds page images + Reddit/YouTube/iFixit search links.
- Citations: `manual:<manual_id>:p<page>` and `forum:<post_id>`.

## Known limits (v1) → next steps
- **Keyword search (BM25), not semantic.** With `TEXT_EMBEDDER=bge-m3` + re-ingest, `/search` fuses dense + sparse automatically.
- **Photo → text only.** ColPali page-image retrieval (`PAGE_EMBEDDER=colpali`) needs a GPU; not enabled.
- **Groq free tier rate limit:** each request makes ~3 model calls; many requests in a row hit
  "too many requests". Space out tests.
- Groq retires models: if you see `model_not_found`, pick another in the Groq Chat Model dropdown.
