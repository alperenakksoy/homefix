"""End-to-end with in-memory Qdrant + offline embedders: schema, upsert, dual retrieval."""
from pathlib import Path

import pytest

qdrant_client = pytest.importorskip("qdrant_client")
from qdrant_client import QdrantClient

from homefix.config import Settings
from homefix.crawlers.forum import load_sample
from homefix.ingestion.chunker import chunk_blocks
from homefix.ingestion.embedders import HashingEmbedder
from homefix.retrieval.router import retrieve
from homefix.schemas import Block, ManualMeta
from homefix.vectorstore.collections import ensure_collections
from homefix.vectorstore.store import upsert_chunks, upsert_forum

SAMPLE = Path(__file__).resolve().parents[1] / "data/sample/forum_posts.json"


def test_dual_retrieval():
    s = Settings(text_dim=256)
    client, emb = QdrantClient(":memory:"), HashingEmbedder(256)
    ensure_collections(client, s)

    meta = ManualMeta("bosch-wan28", "Bosch", "WAN28", "washer")
    bb = (0, 0, 1, 1)
    chunks = chunk_blocks([
        Block(1, bb, "Troubleshooting", "heading"),
        Block(1, bb, "E18 drain pump blocked. Clean the pump filter.", "paragraph"),
        Block(2, bb, "Spin speed can be set to 1400 rpm.", "paragraph"),
    ], meta.manual_id)
    upsert_chunks(client, s, meta, chunks, emb)
    upsert_forum(client, s, load_sample(SAMPLE), emb)

    out = retrieve(client, s, emb, "Bosch washer E18 won't drain", brand="Bosch", k=3)
    assert "E18" in out["manual_chunks"][0].payload["error_codes"]
    assert out["forum_posts"] and all(h.payload["brand"] == "Bosch" for h in out["forum_posts"])
