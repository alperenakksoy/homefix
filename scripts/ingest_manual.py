"""Ingest one manual PDF.

    python scripts/ingest_manual.py manual.pdf --brand Bosch --model WAN28 --type washer
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from qdrant_client import QdrantClient

from homefix.config import get_settings
from homefix.ingestion.embedders import build_page_embedder, build_text_embedder
from homefix.ingestion.pipeline import ingest_manual
from homefix.schemas import ManualMeta

ap = argparse.ArgumentParser()
ap.add_argument("pdf", type=Path)
ap.add_argument("--brand", required=True)
ap.add_argument("--model", required=True)
ap.add_argument("--type", dest="appliance_type", required=True)
args = ap.parse_args()

s = get_settings()
client = QdrantClient(url=s.qdrant_url, api_key=s.qdrant_api_key or None)
meta = ManualMeta(manual_id=f"{args.brand}-{args.model}".lower(), brand=args.brand,
                  model=args.model, appliance_type=args.appliance_type, source_file=args.pdf.name)
print(ingest_manual(args.pdf, meta, client, s,
                    build_text_embedder(s.text_embedder, s.text_dim),
                    build_page_embedder(s.page_embedder)))
