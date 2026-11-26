# Mapping to the course requirements

| Course requirement | Our plan | Status |
|---|---|---|
| Use case with supervisor | Home maintenance & diagnostics (manual + forum + photo) | **Propose** — prototype in `prototype/index.html` |
| Multimodal RAG with n8n (LangChain) | n8n workflow: photo → CLIP page retrieval → VLM reads photo + matched page → agent with text + image search tools → cited answer; see `n8n/` | **Working** (ColPali not enabled: needs GPU; CLIP is the CPU baseline) |
| Training (e.g. Infinity-MM) | Fine-tune a small open VLM (LoRA) on a subset of Infinity-MM instruction data + synthetic appliance Q&A built from our manuals; compare against the un-tuned model | Phase 3 — *confirm scope with supervisor* |
| Prototypical test system (ML in production) | Docker-compose stack, API, logging, eval set, latency/cost dashboard | Partly: Qdrant+n8n in Docker, FastAPI, UI with history/memory, 20 manuals. Missing: API in Docker, eval set, latency/cost logging |
| Peer review between teams | Share eval set + demo; use a shared review checklist | Phase 4 |
| Written reflection on research | Papers below, each tied to a design decision | continuous |

## Papers to read (map each to a decision)
- **ColPali** (Faysse et al., 2024) — why page images + late interaction; ViDoRe benchmark.
- **ColBERT** (Khattab & Zaharia, 2020) — origin of MaxSim late interaction.
- **RAG** (Lewis et al., 2020) — baseline definition.
- **Reciprocal Rank Fusion** (Cormack et al., 2009) — our hybrid fusion.
- **LayoutLMv3** (Huang et al., 2022) — layout-aware document models (alternative to our heuristics).
- **Infinity-MM** (BAAI, 2024) — large-scale multimodal instruction data for training.
- **Self-RAG / Agentic RAG surveys** — when the agent should decide to retrieve, re-query or refuse.
- **LoRA** (Hu et al., 2021) — cheap fine-tuning.

Verify exact titles/years yourself before citing; I am recalling from memory.
