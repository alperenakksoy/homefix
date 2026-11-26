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
    manuals_collection: str = field(default_factory=lambda: _env("MANUALS_COLLECTION", "manuals"))
    forum_collection: str = field(default_factory=lambda: _env("FORUM_COLLECTION", "forum_posts"))
    # CLIP vectors of whole manual pages (image retrieval: photo -> page, text -> page)
    page_images_collection: str = field(default_factory=lambda: _env("PAGE_IMAGES_COLLECTION", "manual_pages"))
    text_embedder: str = field(default_factory=lambda: _env("TEXT_EMBEDDER", "hashing"))
    page_embedder: str = field(default_factory=lambda: _env("PAGE_EMBEDDER", "none"))
    text_dim: int = field(default_factory=lambda: int(_env("TEXT_DIM", "1024")))
    page_dim: int = field(default_factory=lambda: int(_env("PAGE_DIM", "128")))
    data_dir: Path = field(default_factory=lambda: Path(_env("DATA_DIR", "./data")))
    page_dpi: int = field(default_factory=lambda: int(_env("PAGE_DPI", "150")))


def get_settings() -> Settings:
    return Settings()
