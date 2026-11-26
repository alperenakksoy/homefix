"""Load community posts/videos into Qdrant (manuals: scripts/ingest_catalog.py).

    python scripts/seed_sample.py

Community data: data/sample/forum_posts.json plus every data/community/*.json
(files starting with "_" are skipped, e.g. _template.json). See docs/DATA_COLLECTION.md.

Safe to re-run: point IDs are deterministic, so it overwrites instead of duplicating.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from qdrant_client import QdrantClient

from homefix.config import get_settings
from homefix.crawlers.forum import load_sample
from homefix.ingestion.embedders import build_text_embedder
from homefix.vectorstore.collections import ensure_collections
from homefix.vectorstore.store import upsert_forum

s = get_settings()
client = QdrantClient(url=s.qdrant_url, api_key=s.qdrant_api_key or None)
ensure_collections(client, s)
embedder = build_text_embedder(s.text_embedder, s.text_dim)

files = [ROOT / "data/sample/forum_posts.json"] + sorted(
    f for f in (ROOT / "data/community").glob("*.json") if not f.name.startswith("_"))
for f in files:
    print(f"community: {f.relative_to(ROOT)} ->", upsert_forum(client, s, load_sample(f), embedder))
