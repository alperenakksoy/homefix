# Vector DB Schema (Qdrant) — dual routing

Source of truth in code: `src/homefix/vectorstore/collections.py`.

**Current collections:** `manuals_v2` and `forum_v2` (sentence-aligned chunks of at most 200 tokens; `text_dense` is
**bge-small, 384-d**; `text_sparse` is real **BM25** with stemming, IDF applied by Qdrant), plus `manual_pages`
(one CLIP vector per page image). The v1 collections `manuals` / `forum_posts` (220-word chunks, hashing
encoder) are kept as the evaluation baseline. Dimensions come from `TEXT_DIM`; how the collections are searched:
`docs/RAG_PIPELINE.md`.

## Why two collections, not one
Manuals and forum posts differ in **trust, structure, and filters**. Separate collections let us
(1) tune indexes independently, (2) always *label* evidence by origin for the LLM,
(3) apply different freshness/quality rules. The router queries both and keeps results separate.

## Collection `manuals`
One collection, several point **kinds** (`kind` payload). A point only carries the vectors it needs.

| kind | vectors | purpose |
|---|---|---|
| `page` | `page_colpali` (multivector, 128-d, MaxSim, `hnsw m=0`) | visual page retrieval / rerank |
| `paragraph` `table` `figure` | `text_dense` (`TEXT_DIM`: 384 bge-small, cosine) + `text_sparse` (BM25, IDF) | precise text retrieval |

Payload (all keyword/int fields indexed):
```
manual_id, brand, model, appliance_type, language
kind, page_no, section_path[], text, bbox[4], image_path
error_codes[]   <- exact-match filter ("E18")
```

## Collection `forum_posts`
Vectors: `text_dense` + `text_sparse`.
```
post_id, source(reddit|ifixit|forum), url, title, body, accepted_answer
brand, model, appliance_type, error_codes[]
resolved(bool), score(int), created_at(datetime), image_urls[]
```
`resolved` + `score` let us prefer threads that actually ended in a fix.

## Retrieval recipe
1. Filter by `brand`/`model`/`appliance_type` (from the photo/user).
2. Hybrid: dense + sparse prefetch -> **RRF** fusion (rank-based, no score calibration needed).
3. Boost exact `error_codes` hits.
4. Manuals only: ColPali MaxSim re-rank on candidate pages.
5. Return `manual_*` and `forum_*` lists separately, with provenance.

## Idempotency
Point IDs are `uuid5(manual_id | page | kind | text prefix)`: re-ingesting overwrites.

## If you prefer PGVector instead
```sql
CREATE EXTENSION vector;
CREATE TABLE manual_chunks (
  id uuid PRIMARY KEY, manual_id text, brand text, model text, appliance_type text,
  kind text, page_no int, section_path text[], text text, error_codes text[],
  embedding vector(1024), tsv tsvector GENERATED ALWAYS AS (to_tsvector('simple', text)) STORED);
CREATE INDEX ON manual_chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX ON manual_chunks USING gin (tsv);
CREATE INDEX ON manual_chunks USING gin (error_codes);
```
Trade-off: Postgres gives one DB and SQL joins, but has no native multivector/MaxSim,
so ColPali would need a separate store. That is why we default to Qdrant.
