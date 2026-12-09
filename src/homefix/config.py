"""Central configuration, read from environment variables.

Plain dataclass on purpose (no pydantic) so there is zero install friction.
LEARN: keeping all tunables in ONE place makes experiments reproducible, which
matters for the "written reflection" part of the course.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env(key: str, default: str) -> str:
    return os.environ.get(key, default)


@dataclass(frozen=True)
class Settings:
    qdrant_url: str = field(default_factory=lambda: _env("QDRANT_URL", "http://localhost:6333"))
    qdrant_api_key: str = field(default_factory=lambda: _env("QDRANT_API_KEY", ""))
    # v2 = token-sized sentence chunks + bge-small dense + real BM25 (scripts/reindex.py).
    # The v1 collections (manuals, forum_posts) are kept as the baseline for scripts/eval_rag.py.
    manuals_collection: str = field(default_factory=lambda: _env("MANUALS_COLLECTION", "manuals_v2"))
    forum_collection: str = field(default_factory=lambda: _env("FORUM_COLLECTION", "forum_v2"))
    # CLIP vectors of whole manual pages (image retrieval: photo -> page, text -> page)
    page_images_collection: str = field(default_factory=lambda: _env("PAGE_IMAGES_COLLECTION", "manual_pages"))
    text_embedder: str = field(default_factory=lambda: _env("TEXT_EMBEDDER", "bge-small"))   # bge-small | bge-m3 | hashing
    sparse_encoder: str = field(default_factory=lambda: _env("SPARSE_ENCODER", "bm25"))      # bm25 | hashing
    reranker: str = field(default_factory=lambda: _env("RERANKER", "cross-encoder"))         # cross-encoder | lexical
    page_embedder: str = field(default_factory=lambda: _env("PAGE_EMBEDDER", "none"))
    text_dim: int = field(default_factory=lambda: int(_env("TEXT_DIM", "384")))
    # Chunking (tokens) and the context budget sent to the LLM (tokens)
    chunk_tokens: int = field(default_factory=lambda: int(_env("CHUNK_TOKENS", "200")))
    chunk_overlap_tokens: int = field(default_factory=lambda: int(_env("CHUNK_OVERLAP_TOKENS", "30")))
    context_tokens: int = field(default_factory=lambda: int(_env("CONTEXT_TOKENS", "600")))
    page_dim: int = field(default_factory=lambda: int(_env("PAGE_DIM", "128")))
    data_dir: Path = field(default_factory=lambda: Path(_env("DATA_DIR", "./data")))
    page_dpi: int = field(default_factory=lambda: int(_env("PAGE_DPI", "150")))


def get_settings() -> Settings:
    return Settings()
