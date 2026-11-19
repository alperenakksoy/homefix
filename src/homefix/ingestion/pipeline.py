"""Orchestrates: PDF -> page images + blocks -> chunks -> embeddings -> Qdrant."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from qdrant_client import QdrantClient

from homefix.config import Settings
from homefix.ingestion.chunker import chunk_blocks
from homefix.ingestion.embedders import PageEmbedder, TextEmbedder
from homefix.ingestion.pdf_renderer import extract_blocks, render_pages
from homefix.schemas import ManualMeta
from homefix.vectorstore.collections import ensure_collections
from homefix.vectorstore.store import upsert_chunks, upsert_pages


def ingest_manual(pdf: Path, meta: ManualMeta, client: QdrantClient, s: Settings,
                  text_emb: TextEmbedder, page_emb: Optional[PageEmbedder] = None) -> dict:
    ensure_collections(client, s)
    pages = render_pages(pdf, s.data_dir / "pages" / meta.manual_id, s.page_dpi)
    blocks = extract_blocks(pdf)
    chunks = chunk_blocks(blocks, meta.manual_id)

    # Crop images of tables/figures so the VLM can later *look* at them.
    # (TODO Phase 2: crop chunk.bbox from the page PNG and set chunk.image_path.)

    n_chunks = upsert_chunks(client, s, meta, chunks, text_emb)
    n_pages = upsert_pages(client, s, meta, pages, page_emb) if page_emb else 0
    return {"pages_rendered": len(pages), "chunks": n_chunks, "page_vectors": n_pages,
            "tables": sum(c.kind == "table" for c in chunks),
            "figures": sum(c.kind == "figure" for c in chunks)}
