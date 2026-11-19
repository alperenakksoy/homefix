"""Write path: turn domain objects into Qdrant points."""
from __future__ import annotations

import uuid
from dataclasses import asdict
from typing import List, Optional

from qdrant_client import QdrantClient, models

from homefix.config import Settings
from homefix.ingestion.embedders import (PageEmbedder, TextEmbedder, sparse_encode)
from homefix.schemas import ForumPost, ManualChunk, ManualMeta, PageImage
from homefix.vectorstore.collections import V_PAGE, V_SPARSE, V_TEXT

_NS = uuid.UUID("6f1c1d1e-0000-4000-8000-00000000f1a0")


def point_id(*parts: object) -> str:
    """Deterministic ID => re-ingesting the same manual overwrites, never duplicates."""
    return str(uuid.uuid5(_NS, "|".join(map(str, parts))))


def _sv(text: str) -> models.SparseVector:
    idx, val = sparse_encode(text)
    return models.SparseVector(indices=idx, values=val)


def upsert_chunks(client: QdrantClient, s: Settings, meta: ManualMeta,
                  chunks: List[ManualChunk], embedder: TextEmbedder, batch: int = 64) -> int:
    for i in range(0, len(chunks), batch):
        part = chunks[i:i + batch]
        dense = embedder.embed([c.text or " ".join(c.section_path) for c in part])
        points = []
        for c, d in zip(part, dense):
            payload = {**asdict(c), "brand": meta.brand, "model": meta.model,
                       "appliance_type": meta.appliance_type, "language": meta.language}
            points.append(models.PointStruct(
                id=point_id(c.manual_id, c.page_no, c.kind, c.text[:80]),
                vector={V_TEXT: d, V_SPARSE: _sv(c.text)},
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
                           vector={V_TEXT: d, V_SPARSE: _sv(t)}, payload=asdict(p))
        for p, d, t in zip(posts, dense, texts)])
    return len(posts)
