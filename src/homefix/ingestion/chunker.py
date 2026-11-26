"""Step 2: layout-aware chunking. Pure Python, fully unit-tested.

Rules (the "don't lose tables/diagrams" part):
  1. A heading starts a new section; chunks never cross a heading.
  2. Tables are ONE chunk, never split, even if oversized.
  3. A figure is bound to its caption (and the paragraph just before it) so the
     diagram becomes searchable by text, and the crop image is kept for the VLM.
  4. Paragraphs are packed up to `max_words`, with a small overlap.
  5. Error codes (E24, F-03, 5E ...) are extracted into payload for exact-match
     filtering. Dense embeddings are bad at "E24 vs E42"; filters are not.
"""
from __future__ import annotations

import re
from typing import List

from homefix.schemas import Block, ManualChunk

# Matches things like E24, E:24 (Bosch), F-03, H20, 5E, UE, "Err 12". Tune per brand.
ERROR_CODE_RE = re.compile(r"\b(?:[A-Z]{1,2}[-:]?\d{1,3}|\d[A-Z]|Err\s?\d{1,3})\b")


def find_error_codes(text: str) -> List[str]:
    """Canonical form: no separators, so "E:24", "E-24" and "E24" all match each other."""
    return sorted({re.sub(r"[\s:\-]", "", m.group(0)) for m in ERROR_CODE_RE.finditer(text)})


def chunk_blocks(
    blocks: List[Block],
    manual_id: str,
    max_words: int = 220,
    overlap_words: int = 30,
) -> List[ManualChunk]:
    chunks: List[ManualChunk] = []
    section: List[str] = []
    buf: List[Block] = []

    def flush() -> None:
        if not buf:
            return
        words = " ".join(b.text for b in buf).split()
        step = max_words - overlap_words
        for start in range(0, max(len(words), 1), step):
            piece = " ".join(words[start:start + max_words])
            if piece:
                chunks.append(_make(manual_id, buf[0].page_no, section, "paragraph", piece, buf))
            if start + max_words >= len(words):
                break
        buf.clear()

    for i, b in enumerate(blocks):
        if b.kind == "heading":
            flush()
            section = (section[:1] + [b.text]) if section else [b.text]
        elif b.kind == "table":
            flush()
            chunks.append(_make(manual_id, b.page_no, section, "table", b.text, [b], bbox=b.bbox))
        elif b.kind == "figure":
            flush()
            nxt = blocks[i + 1] if i + 1 < len(blocks) else None
            caption = nxt.text if nxt and nxt.kind == "caption" and nxt.page_no == b.page_no else ""
            chunks.append(_make(manual_id, b.page_no, section, "figure", caption, [b], bbox=b.bbox))
        elif b.kind == "caption":
            # consumed by the preceding figure; if orphaned, treat as paragraph
            if not (i > 0 and blocks[i - 1].kind == "figure"):
                buf.append(b)
        else:
            buf.append(b)
    flush()
    return chunks


def _make(manual_id, page_no, section, kind, text, src_blocks, bbox=None) -> ManualChunk:
    return ManualChunk(
        manual_id=manual_id,
        page_no=page_no,
        section_path=list(section),
        kind=kind,
        text=text,
        bbox=bbox or (src_blocks[0].bbox if src_blocks else None),
        error_codes=find_error_codes(text),
    )
