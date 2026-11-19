"""Step 1 of ingestion: turn a PDF into (a) page images and (b) layout blocks.

LEARN: Classic RAG extracts text and throws the page away. For manuals that
loses wiring diagrams, exploded views and tables. We keep BOTH views of every
page: the image (for vision models) and typed text blocks (for precise,
citeable text retrieval).
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import List, Tuple

from homefix.schemas import Block, PageImage


def render_pages(pdf_path: Path, out_dir: Path, dpi: int = 150) -> List[PageImage]:
    """Rasterise each page to PNG. ColPali consumes these images directly."""
    import fitz  # PyMuPDF, imported lazily so unit tests don't need it

    out_dir.mkdir(parents=True, exist_ok=True)
    pages: List[PageImage] = []
    with fitz.open(pdf_path) as doc:
        for i, page in enumerate(doc, start=1):
            pix = page.get_pixmap(dpi=dpi)
            path = out_dir / f"page_{i:04d}.png"
            pix.save(path)
            pages.append(PageImage(i, str(path), pix.width, pix.height))
    return pages


def extract_blocks(pdf_path: Path) -> List[Block]:
    """Extract text/table/figure blocks with bounding boxes.

    Heuristics (swap for LayoutLMv3 / docling / unstructured later):
      * font size clearly above body size  -> heading
      * PyMuPDF `find_tables()` regions    -> table (kept whole, never split)
      * image blocks                       -> figure
    """
    import fitz

    blocks: List[Block] = []
    with fitz.open(pdf_path) as doc:
        for i, page in enumerate(doc, start=1):
            table_boxes = [t.bbox for t in page.find_tables().tables]
            for t in page.find_tables().tables:
                rows = t.extract()
                text = "\n".join(" | ".join(c or "" for c in r) for r in rows)
                blocks.append(Block(i, tuple(t.bbox), text, kind="table"))

            for b in page.get_text("dict")["blocks"]:
                bbox = tuple(b["bbox"])
                if _inside_any(bbox, table_boxes):
                    continue  # already captured as part of a table
                if b["type"] == 1:  # image
                    blocks.append(Block(i, bbox, "", kind="figure"))
                    continue
                text, size = _block_text_and_size(b)
                if text.strip():
                    blocks.append(Block(i, bbox, text.strip(), "paragraph", size))
    return _label_headings(blocks)


def _block_text_and_size(b: dict) -> Tuple[str, float]:
    sizes, parts = [], []
    for line in b.get("lines", []):
        for span in line["spans"]:
            parts.append(span["text"])
            sizes.append(span["size"])
        parts.append("\n")
    return "".join(parts), (max(sizes) if sizes else 10.0)


def _inside_any(bbox, boxes) -> bool:
    cx, cy = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
    return any(x0 <= cx <= x1 and y0 <= cy <= y1 for x0, y0, x1, y1 in boxes)


def _label_headings(blocks: List[Block]) -> List[Block]:
    """Mark blocks whose font is >=15% larger than the document's body size."""
    sizes = sorted(b.font_size for b in blocks if b.kind == "paragraph")
    if not sizes:
        return blocks
    body = sizes[len(sizes) // 2]  # median font size = body text
    for b in blocks:
        if b.kind == "paragraph" and b.font_size >= body * 1.15 and len(b.text) < 120:
            b.kind = "heading"
        elif b.kind == "paragraph" and re.match(r"^(fig(ure)?\.?\s*\d+)", b.text, re.I):
            b.kind = "caption"
    return blocks
