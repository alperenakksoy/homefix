# API contract (frontend ⇄ backend)

Source of truth: `frontend/src/api/types.ts`. If you change one, change the other in the same merge request.

| Method | Path | Body | Returns |
|---|---|---|---|
| GET | `/manuals` | – | `Manual[]` |
| POST | `/manuals` | multipart: `file` (PDF), `brand`, `model`, `appliance_type` | `Manual` (after ingestion) |
| POST | `/diagnose` | multipart: `text`, `manual_ids` (JSON string), `image` (optional) | `DiagnoseResponse` |

`DiagnoseResponse` fields: `diagnosis`, `confidence` (0–1), `extracted{error_code,brand,appliance_type}`,
`steps[{text,citations[]}]`, `safety_note`, `manual_evidence[]`, `forum_evidence[]`, `trace[{title,detail}]`.

Citations are ids like `manual:p31` / `forum:r1` that must match an `id` in the evidence lists.

In dev, Vite proxies `/api/*` to the backend. Set `VITE_API_MODE=real` in `frontend/.env` to use it.
- `API_TARGET=n8n` (default): `/api/*` → `http://localhost:5678/webhook/*` (workflows in `n8n/workflows/`; `POST /manuals` upload not implemented yet)
- `API_TARGET=fastapi`: `/api/*` → `http://localhost:8000/*`
