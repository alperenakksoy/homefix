# HomeFix — Multimodal Home Maintenance & Diagnostics (RAG)

Upload appliance manuals, describe a problem + photo of the error code → get a grounded fix that
combines the **official manual** with **similar real-world forum cases**.

- **Pitch prototype (open this first):** `prototype/index.html` (static, no install)
- Architecture: `docs/ARCHITECTURE.md` · DB schema: `docs/DB_SCHEMA.md` · Course mapping: `docs/COURSE_MAPPING.md`
- Learning guide: `LEARNING.md`

## Layout
```
src/homefix/
  config.py  schemas.py
  ingestion/    pdf_renderer.py  chunker.py  embedders.py  pipeline.py
  vectorstore/  collections.py (schema)  store.py (writes)
  retrieval/    router.py (dual-route hybrid search)
  crawlers/     forum.py (stub + sample loader)
scripts/        init_qdrant.py  ingest_manual.py
n8n/            agent workflow skeleton (Phase 2)
tests/  data/sample/  docs/  prototype/
```

## Quick start
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest                                   # runs offline, in-memory Qdrant
docker compose up -d                     # Qdrant :6333, n8n :5678
python scripts/init_qdrant.py
```

## Roadmap
1. **Phase 1 (this commit):** architecture, ingestion, schema, prototype
2. Phase 2: n8n agent, VLM photo reading, grounded synthesis with citations
3. Phase 3: fine-tune small VLM (Infinity-MM subset), deploy test system
4. Phase 4: evaluation (text-only vs hybrid), peer review, written reflection
