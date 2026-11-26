"""Download (if missing) and ingest every manual in data/manuals_catalog.json.

    python scripts/ingest_catalog.py            # all manuals
    python scripts/ingest_catalog.py bosch-shx9pcl5n midea-mlh25n7bww   # just these

Many manuals bundle English + French + Spanish in one PDF. We keep only the
English pages' text, but keep the ORIGINAL page numbers so "Manual p.31"
matches the real PDF. Safe to re-run (deterministic point IDs).
"""
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from qdrant_client import QdrantClient

from homefix.config import get_settings
from homefix.ingestion.embedders import build_page_embedder, build_text_embedder
from homefix.ingestion.pipeline import ingest_pdf
from homefix.schemas import ManualMeta
from homefix.vectorstore.collections import ensure_collections

def download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=120) as r, open(dest, "wb") as f:
        f.write(r.read())
    if dest.read_bytes()[:5] != b"%PDF-":
        dest.unlink()
        raise RuntimeError(f"not a PDF: {url}")


def main(only: list) -> None:
    s = get_settings()
    client = QdrantClient(url=s.qdrant_url, api_key=s.qdrant_api_key or None)
    ensure_collections(client, s)
    text_emb = build_text_embedder(s.text_embedder, s.text_dim)
    page_emb = build_page_embedder(s.page_embedder)

    catalog = json.loads((ROOT / "data/manuals_catalog.json").read_text())["manuals"]
    for m in catalog:
        if only and m["manual_id"] not in only:
            continue
        pdf = ROOT / "data/manuals" / f"{m['manual_id']}.pdf"
        try:
            if not pdf.exists():
                print(f"downloading {m['manual_id']} ...", flush=True)
                download(m["url"], pdf)
            meta = ManualMeta(manual_id=m["manual_id"], brand=m["brand"], model=m["model"],
                              appliance_type=m["appliance_type"], source_file=pdf.name)
            r = ingest_pdf(pdf, meta, client, s, text_emb, page_emb)
            print(f"{m['manual_id']:24} en_pages={r['kept_pages']:3}/{r['pages']:3} chunks={r['chunks']:4} "
                  f"error_codes={len(r['error_codes'])} e.g. {r['error_codes'][:8]}", flush=True)
        except Exception as e:  # one bad manual must not stop the rest
            print(f"{m['manual_id']:24} FAILED: {e}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
