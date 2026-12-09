"""Build the v2 collections from the PDFs already on disk (no downloads, no CLIP re-run).

    python scripts/reindex.py            # creates manuals_v2 + forum_v2 (skips if they exist)
    python scripts/reindex.py --recreate # drop and rebuild them

v2 = token-sized, sentence-aligned chunks + bge-small dense vectors + real BM25.
The v1 collections (manuals, forum_posts) are left untouched: scripts/eval_rag.py
compares against them. Uploaded manuals (data/manuals/uploads) get their
brand/model/category from the v1 payloads, since the catalog doesn't list them.
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from qdrant_client import QdrantClient

from homefix.config import get_settings
from homefix.crawlers.forum import load_sample
from homefix.ingestion.embedders import build_text_embedder
from homefix.ingestion.pipeline import ingest_pdf
from homefix.schemas import ManualMeta
from homefix.vectorstore.collections import ensure_collections
from homefix.vectorstore.store import upsert_forum

OLD_MANUALS = "manuals"


def metas_from_v1(client) -> dict:
    out, off = {}, None
    if OLD_MANUALS not in {c.name for c in client.get_collections().collections}:
        return out
    while True:
        pts, off = client.scroll(OLD_MANUALS, limit=1000, offset=off, with_vectors=False,
                                 with_payload=["manual_id", "brand", "model", "appliance_type"])
        for p in pts:
            d = p.payload or {}
            out.setdefault(d.get("manual_id"), d)
        if off is None:
            return out


def main(recreate: bool) -> None:
    s = get_settings()
    client = QdrantClient(url=s.qdrant_url, api_key=s.qdrant_api_key or None, check_compatibility=False)
    existing = {c.name for c in client.get_collections().collections}
    for name in (s.manuals_collection, s.forum_collection):
        if name in existing and recreate:
            client.delete_collection(name)
        elif name in existing:
            sys.exit(f"{name} exists; use --recreate to rebuild it")
    ensure_collections(client, s)
    emb = build_text_embedder(s.text_embedder, s.text_dim)
    print(f"collections {s.manuals_collection}/{s.forum_collection} · embedder {s.text_embedder} "
          f"· sparse {s.sparse_encoder} · chunks {s.chunk_tokens} tokens (overlap {s.chunk_overlap_tokens})")

    catalog = {m["manual_id"]: m for m in json.loads((ROOT / "data/manuals_catalog.json").read_text())["manuals"]}
    v1 = metas_from_v1(client)
    jobs = [(mid, ROOT / "data/manuals" / f"{mid}.pdf", m) for mid, m in catalog.items()]
    for pdf in sorted((ROOT / "data/manuals/uploads").glob("*.pdf")):
        if pdf.stem not in catalog and pdf.stem in v1:
            jobs.append((pdf.stem, pdf, v1[pdf.stem]))

    total = 0
    for mid, pdf, m in jobs:
        if not pdf.exists():
            print(f"{mid:26} missing PDF (run scripts/ingest_catalog.py first)")
            continue
        t0 = time.time()
        meta = ManualMeta(manual_id=mid, brand=m["brand"], model=m["model"], appliance_type=m["appliance_type"],
                          source_file=pdf.name)
        r = ingest_pdf(pdf, meta, client, s, emb)
        total += r["chunks"]
        print(f"{mid:26} chunks={r['chunks']:4}  codes={len(r['error_codes']):3}  {time.time() - t0:4.1f}s", flush=True)

    files = [ROOT / "data/sample/forum_posts.json"] + sorted(
        f for f in (ROOT / "data/community").glob("*.json") if not f.name.startswith("_"))
    posts = sum(upsert_forum(client, s, load_sample(f), emb) for f in files)
    print(f"done: {total} manual chunks, {posts} community posts")


if __name__ == "__main__":
    main("--recreate" in sys.argv)
