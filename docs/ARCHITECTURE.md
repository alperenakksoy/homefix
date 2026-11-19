# Architecture & Vision-Aware Ingestion

## System overview

```
 USER (phone)                        n8n AGENT (LangChain nodes)                      STORES
 ┌──────────────┐  text+photo  ┌───────────────────────────────────────┐
 │ web / mobile │ ───────────► │ 1. VLM reads photo -> error code,      │
 │ prototype    │              │    appliance, symptoms (structured)    │
 └──────────────┘              │ 2. Router tool: manuals / forum / both │ ──► Qdrant: manuals
        ▲                      │ 3. Retrieve (hybrid + ColPali rerank)  │ ──► Qdrant: forum_posts
        │ answer +             │ 4. Grounded synthesis (cite sources)   │
        │ citations            │ 5. Safety check (gas/electric -> pro)  │
        └───────────────────── └───────────────────────────────────────┘
                                         ▲ offline
                       ingestion: PDF -> pages + blocks -> chunks -> vectors
                       crawler:   Reddit/iFixit API -> cleaned posts -> vectors
```

## The problem with text-only PDF RAG

A manual's most useful content is often *not* prose: error-code tables, exploded
part diagrams, wiring schematics, "press and hold for 3 s" icons. Text extraction
flattens tables into word soup and drops diagrams entirely.

## Our approach: two complementary views of every page

| View | Tool | Gives us | Weakness |
|---|---|---|---|
| **Visual** | ColPali (page image -> ~1030 patch vectors, MaxSim) | Finds the right *page* even if the answer is a diagram or table; no OCR needed | Heavy storage; returns pages not exact sentences |
| **Textual/layout** | PyMuPDF blocks (+ table finder) -> layout-aware chunks -> bge-m3 dense + sparse | Precise, quotable text; exact error-code filters | Blind to diagrams (we bind captions to figures) |

At query time: **cheap text stage finds candidates, ColPali re-ranks pages**, and the
top page *images* are handed to the VLM together with the text chunks.

### Chunking rules (implemented in `ingestion/chunker.py`, tested)
1. Chunks never cross a heading; the heading path is stored (`["Troubleshooting","Error codes"]`).
2. A table is one chunk, never split.
3. A figure is bound to its caption; its bbox allows cropping the region for the VLM.
4. Prose is packed to ~220 words with 30-word overlap.
5. Error codes are regex-extracted into a filterable payload field.

### Why not ONLY ColPali?
Storage: one page = ~1030 x 128 floats (~0.5 MB at fp32). 300 manuals x 100 pages = ~15 GB.
Mitigations: fp16/binary quantisation, `hnsw m=0` + re-rank only (already done),
or mean-pooled page vectors for the first stage.

### Why not ONLY text?
It silently fails on diagram-only answers. We will *measure* this in the evaluation
(Phase 4): same question set, text-only vs. hybrid, compare recall@k. That comparison
is great material for the written reflection.

## Model options (decide with supervisor)

| Role | Default | Alternative |
|---|---|---|
| Page embeddings | `vidore/colpali-v1.3` | ColQwen2 (better multilingual), ColSmol (laptop-friendly) |
| Dense text | `BAAI/bge-m3` | `multilingual-e5-large` |
| Layout parsing | PyMuPDF heuristics | LayoutLMv3, docling, unstructured |
| Photo understanding + synthesis | Qwen2-VL-7B / hosted Claude | fine-tuned small VLM (see COURSE_MAPPING) |
