"""Create the Qdrant collections. Safe to re-run.

    python scripts/init_qdrant.py            # uses QDRANT_URL
    python scripts/init_qdrant.py --memory   # in-process Qdrant, no Docker needed
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from qdrant_client import QdrantClient

from homefix.config import get_settings
from homefix.vectorstore.collections import ensure_collections

ap = argparse.ArgumentParser()
ap.add_argument("--memory", action="store_true", help="in-memory Qdrant (demo/testing)")
args = ap.parse_args()

s = get_settings()
client = QdrantClient(":memory:") if args.memory else QdrantClient(url=s.qdrant_url, api_key=s.qdrant_api_key or None)
ensure_collections(client, s)
for c in client.get_collections().collections:
    print("collection:", c.name)
