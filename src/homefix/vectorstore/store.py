"""Write path: turn domain objects into Qdrant points."""
from __future__ import annotations

import uuid
from dataclasses import asdict
from typing import List, Optional

from qdrant_client import QdrantClient, models

from homefix.config import Settings
from homefix.ingestion.embedders import PageEmbedder, TextEmbedder, build_sparse_encoder
from homefix.schemas import ForumPost, ManualChunk, ManualMeta, PageImage
from homefix.vectorstore.collections import V_PAGE, V_SPARSE, V_TEXT

_NS = uuid.UUID("6f1c1d1e-0000-4000-8000-00000000f1a0")


def point_id(*parts: object) -> str:
    """Deterministic ID => re-ingesting the same manual overwrites, never duplicates."""
    return str(uuid.uuid5(_NS, "|".join(map(str, parts))))


def _svs(s: Settings, texts: List[str]) -> List[models.SparseVector]:
    """BM25 vectors for documents (the query side is in homefix.rag.search)."""
    return [models.SparseVector(indices=i, values=v)
            for i, v in build_sparse_encoder(s.sparse_encoder).encode_docs(texts)]


def chunk_index_text(c: ManualChunk) -> str:
    """What we embed for a chunk: its section path + text. The heading carries
    meaning the chunk text often lacks ("Troubleshooting > Water in the base")."""
    head = " > ".join(p.strip() for p in c.section_path[-2:] if p.strip())
    return f"{head}: {c.text}" if head else c.text


def upsert_chunks(client: QdrantClient, s: Settings, meta: ManualMeta,
                  chunks: List[ManualChunk], embedder: TextEmbedder, batch: int = 64) -> int:
    for i in range(0, len(chunks), batch):
        part = chunks[i:i + batch]
        texts = [chunk_index_text(c) for c in part]
        dense = embedder.embed(texts)
        sparse = _svs(s, texts)
        points = []
        for c, d, sv in zip(part, dense, sparse):
            payload = {**asdict(c), "brand": meta.brand, "model": meta.model,
                       "appliance_type": meta.appliance_type, "language": meta.language}
            points.append(models.PointStruct(
                id=point_id(c.manual_id, c.page_no, c.kind, c.text[:80]),
                vector={V_TEXT: d, V_SPARSE: sv},
                payload=payload))
        client.upsert(s.manuals_collection, points)
    return len(chunks)


def upsert_pages(client: QdrantClient, s: Settings, meta: ManualMeta,
                 pages: List[PageImage], embedder: PageEmbedder) -> int:
    """One point per page holding the ColPali multivector (~1000 x 128)."""
    for p in pages:
        mv = embedder.embed_images([p.path])[0]
        client.upsert(s.manuals_collection, [models.PointStruct(
            id=point_id(meta.manual_id, p.page_no, "page"),
            vector={V_PAGE: mv},
            payload={"manual_id": meta.manual_id, "page_no": p.page_no, "kind": "page",
                     "image_path": p.path, "brand": meta.brand, "model": meta.model,
                     "appliance_type": meta.appliance_type, "language": meta.language})])
    return len(pages)


def upsert_forum(client: QdrantClient, s: Settings, posts: List[ForumPost],
                 embedder: TextEmbedder) -> int:
    texts = [f"{p.title}\n{p.body}\n{p.accepted_answer or ''}" for p in posts]
    dense = embedder.embed(texts)
    client.upsert(s.forum_collection, [
        models.PointStruct(id=point_id(p.source, p.post_id),
                           vector={V_TEXT: d, V_SPARSE: sv}, payload=asdict(p))
        for p, d, sv in zip(posts, dense, _svs(s, texts))])
    return len(posts)
