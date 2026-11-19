"""Qdrant collection definitions: the single source of truth for the DB schema.

Two collections = the "dual routing":
  manuals      official, trusted, structured   (pages + chunks, ColPali + dense + sparse)
  forum_posts  community, noisy, unstructured  (dense + sparse [+ image later])

See docs/DB_SCHEMA.md for the human-readable version.
"""
from __future__ import annotations

from qdrant_client import QdrantClient, models

from homefix.config import Settings

# Named vectors (a point may carry any subset of them)
V_TEXT = "text_dense"
V_SPARSE = "text_sparse"
V_PAGE = "page_colpali"


def _text_vectors(dim: int) -> dict:
    return {V_TEXT: models.VectorParams(size=dim, distance=models.Distance.COSINE)}


def _sparse() -> dict:
    # IDF modifier: Qdrant down-weights common words at query time (BM25 behaviour)
    return {V_SPARSE: models.SparseVectorParams(modifier=models.Modifier.IDF)}


def create_manuals(client: QdrantClient, s: Settings) -> None:
    vectors = _text_vectors(s.text_dim)
    vectors[V_PAGE] = models.VectorParams(
        size=s.page_dim,
        distance=models.Distance.COSINE,
        # ColPali: a point holds MANY vectors; score = sum over query tokens of
        # the best-matching patch (MaxSim).
        multivector_config=models.MultiVectorConfig(comparator=models.MultiVectorComparator.MAX_SIM),
        # Don't build an HNSW graph over ~1000 vectors/page: we use this vector
        # only to RE-RANK candidates found by the cheap dense/sparse stage.
        hnsw_config=models.HnswConfigDiff(m=0),
    )
    client.create_collection(s.manuals_collection, vectors_config=vectors,
                             sparse_vectors_config=_sparse())
    for field, schema in [
        ("manual_id", "keyword"), ("brand", "keyword"), ("model", "keyword"),
        ("appliance_type", "keyword"), ("kind", "keyword"),      # page|paragraph|table|figure
        ("error_codes", "keyword"), ("page_no", "integer"), ("language", "keyword"),
    ]:
        client.create_payload_index(s.manuals_collection, field, _schema(schema))


def create_forum(client: QdrantClient, s: Settings) -> None:
    client.create_collection(s.forum_collection, vectors_config=_text_vectors(s.text_dim),
                             sparse_vectors_config=_sparse())
    for field, schema in [
        ("source", "keyword"), ("brand", "keyword"), ("model", "keyword"),
        ("appliance_type", "keyword"), ("error_codes", "keyword"),
        ("resolved", "bool"), ("score", "integer"), ("created_at", "datetime"),
    ]:
        client.create_payload_index(s.forum_collection, field, _schema(schema))


def _schema(name: str):
    return {
        "keyword": models.PayloadSchemaType.KEYWORD,
        "integer": models.PayloadSchemaType.INTEGER,
        "bool": models.PayloadSchemaType.BOOL,
        "datetime": models.PayloadSchemaType.DATETIME,
    }[name]


def ensure_collections(client: QdrantClient, s: Settings) -> None:
    existing = {c.name for c in client.get_collections().collections}
    if s.manuals_collection not in existing:
        create_manuals(client, s)
    if s.forum_collection not in existing:
        create_forum(client, s)
