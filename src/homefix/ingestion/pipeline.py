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
    chunks = chunk_blocks(blocks, meta.manual_id, s.chunk_tokens, s.chunk_overlap_tokens)

    # Crop images of tables/figures so the VLM can later *look* at them.
    # (TODO Phase 2: crop chunk.bbox from the page PNG and set chunk.image_path.)

    n_chunks = upsert_chunks(client, s, meta, chunks, text_emb)
    n_pages = upsert_pages(client, s, meta, pages, page_emb) if page_emb else 0
    return {"pages_rendered": len(pages), "chunks": n_chunks, "page_vectors": n_pages,
            "tables": sum(c.kind == "table" for c in chunks),
            "figures": sum(c.kind == "figure" for c in chunks)}


# --------------------------------------------------------------------------- #
# Used by scripts/ingest_catalog.py AND the upload endpoint (homefix.api).
# --------------------------------------------------------------------------- #
import re as _re

_LANG = {
    "en": r"\b(the|and|to|of|water|with|your|not)\b",
    "fr": r"\b(le|la|les|et|des|eau|avec|votre|pas)\b",
    "es": r"\b(el|los|las|y|agua|con|su|para)\b",
}


def english_pages(pdf: Path) -> set:
    """Pages whose text looks English (pages with no text, e.g. diagrams, are kept).

    Many manuals bundle EN + FR + ES; indexing all three triples every match.
    """
    import fitz
    keep = set()
    with fitz.open(pdf) as doc:
        for i, page in enumerate(doc, start=1):
            t = page.get_text().lower()
            score = {k: len(_re.findall(rx, t)) for k, rx in _LANG.items()}
            if score["en"] >= max(score["fr"], score["es"]):
                keep.add(i)
    return keep


def ingest_pdf(pdf: Path, meta: ManualMeta, client: QdrantClient, s: Settings,
               text_emb: TextEmbedder, page_emb: Optional[PageEmbedder] = None,
               english_only: bool = True) -> dict:
    """Like ingest_manual, but keeps only English pages (original page numbers kept)
    and skips re-rendering page images that already exist."""
    from homefix.schemas import PageImage
    ensure_collections(client, s)
    keep = english_pages(pdf) if english_only else None
    blocks = [b for b in extract_blocks(pdf) if keep is None or b.page_no in keep]
    chunks = chunk_blocks(blocks, meta.manual_id, s.chunk_tokens, s.chunk_overlap_tokens)
    page_dir = s.data_dir / "pages" / meta.manual_id
    if page_dir.exists() and any(page_dir.glob("page_*.png")):
        pages = [PageImage(int(p.stem[5:]), str(p), 0, 0) for p in sorted(page_dir.glob("page_*.png"))]
    else:
        pages = render_pages(pdf, page_dir, s.page_dpi)
    n = upsert_chunks(client, s, meta, chunks, text_emb)
    if page_emb:
        upsert_pages(client, s, meta, [p for p in pages if keep is None or p.page_no in keep], page_emb)
    return {"pages": len(pages), "kept_pages": len(keep) if keep is not None else len(pages), "chunks": n,
            "error_codes": sorted({c for ch in chunks for c in ch.error_codes})}
