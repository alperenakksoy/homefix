"""Embed every rendered manual page (data/pages/<manual_id>/page_*.png) with CLIP
into the `manual_pages` collection, for image retrieval (photo -> page, text -> page).

    python scripts/index_page_images.py              # all manuals in Qdrant
    python scripts/index_page_images.py hisense-75u7g

Only pages kept by the English filter are indexed. Safe to re-run.
"""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from qdrant_client import QdrantClient

from homefix.config import get_settings
from homefix.ingestion.pipeline import english_pages
from homefix.vision import index_pages

s = get_settings()
client = QdrantClient(url=s.qdrant_url, api_key=s.qdrant_api_key or None)

# One payload per manual, taken from the text collection
manuals, offset = {}, None
while True:
    pts, offset = client.scroll(s.manuals_collection, limit=1000, offset=offset, with_vectors=False,
                                with_payload=["manual_id", "brand", "model", "appliance_type"])
    for p in pts:
        manuals.setdefault(p.payload["manual_id"], p.payload)
    if offset is None:
        break

only = set(sys.argv[1:])
for mid, m in sorted(manuals.items()):
    if only and mid not in only:
        continue
    pdf = next((f for f in [ROOT / "data/manuals" / f"{mid}.pdf", ROOT / "data/manuals/uploads" / f"{mid}.pdf"] if f.exists()), None)
    pages = english_pages(pdf) if pdf else None
    t = time.time()
    n = index_pages(client, s, mid, m.get("brand", ""), m.get("model", ""), m.get("appliance_type", ""), pages)
    print(f"{mid:30} {n:4} pages  {time.time() - t:5.1f}s", flush=True)
