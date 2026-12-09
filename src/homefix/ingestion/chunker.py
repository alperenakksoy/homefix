"""Step 2: layout-aware chunking. Pure Python, fully unit-tested.

Rules (the "don't lose tables/diagrams" part):
  1. A heading starts a new section; chunks never cross a heading.
  2. Tables are ONE chunk, never split, even if oversized.
  3. A figure is bound to its caption (and the paragraph just before it) so the
     diagram becomes searchable by text, and the crop image is kept for the VLM.
  4. Paragraphs are split into SENTENCES and packed up to `max_tokens` tokens,
     carrying the last sentence(s) (<= `overlap_tokens`) into the next chunk.
     Sized in tokens because tokens are what the LLM/budget counts; cut at
     sentences because a half sentence is useless evidence (see homefix/tokens.py).
  5. Error codes (E24, F-03, 5E ...) are extracted into payload for exact-match
     filtering. Dense embeddings are bad at "E24 vs E42"; filters are not.
"""
from __future__ import annotations

import re
from typing import List

from homefix.schemas import Block, ManualChunk
from homefix.tokens import count_tokens

# Matches things like E24, E:24 (Bosch), F-03, H20, 5E, UE, "Err 12". Tune per brand.
ERROR_CODE_RE = re.compile(r"\b(?:[A-Z]{1,2}[-:]?\d{1,3}|\d[A-Z]|Err\s?\d{1,3})\b")


def find_error_codes(text: str) -> List[str]:
    """Canonical form: no separators, so "E:24", "E-24" and "E24" all match each other."""
    return sorted({re.sub(r"[\s:\-]", "", m.group(0)) for m in ERROR_CODE_RE.finditer(text)})


# Sentence ends (". " before a capital/digit/bullet), line breaks, and bullets
# like "▶ Clean the filter" each start a new sentence.
_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"(▶•■●➔])|\s*\n+\s*|\s+(?=[▶•■●➔])")
_NUMBERING = re.compile(r"^\(?\d{1,2}[.)]$")


def split_sentences(text: str) -> List[str]:
    """Manual-friendly sentence splitter ("1. Descale it. 2. Run it." -> 2 sentences)."""
    out: List[str] = []
    pending = ""
    for piece in _SENT_SPLIT.split(text or ""):
        piece = piece.strip()
        if not piece:
            continue
        if _NUMBERING.match(piece):       # "1." alone: glue to the next sentence
            pending = f"{pending} {piece}".strip()
            continue
        out.append(f"{pending} {piece}".strip() if pending else piece)
        pending = ""
    if pending:
        out.append(pending)
    return out


def _unwrap(text: str) -> str:
    """Undo PDF line wrapping: "elimi-\\nnating" -> "eliminating", other newlines -> spaces."""
    text = re.sub(r"(?<=[a-z])-\s*\n\s*(?=[a-z])", "", text)
    return re.sub(r"\s*\n\s*", " ", text).strip()


def _hard_split(sentence: str, max_tokens: int, overlap_tokens: int) -> List[str]:
    """A 'sentence' longer than a chunk (e.g. a run-on spec list): token windows over words."""
    words = sentence.split()
    cost = [count_tokens(" " + w) for w in words]
    pieces, start = [], 0
    while start < len(words):
        end, used = start, 0
        while end < len(words) and (used + cost[end] <= max_tokens or end == start):
            used += cost[end]
            end += 1
        pieces.append(" ".join(words[start:end]))
        if end >= len(words):
            break
        back, kept = end, 0                       # step back so windows overlap
        while back - 1 > start and kept + cost[back - 1] <= overlap_tokens:
            back -= 1
            kept += cost[back]
        start = back
    return pieces


def pack_sentences(text: str, max_tokens: int, overlap_tokens: int) -> List[str]:
    sents: List[str] = []
    for s in split_sentences(text):
        sents += _hard_split(s, max_tokens, overlap_tokens) if count_tokens(s) > max_tokens else [s]
    pieces: List[str] = []
    cur: List[str] = []
    used = 0
    for s in sents:
        n = count_tokens(s)
        if cur and used + n > max_tokens:
            pieces.append(" ".join(cur))
            carry: List[str] = []                 # overlap: last sentence(s) of the previous chunk
            kept = 0
            for prev in reversed(cur):
                t = count_tokens(prev)
                if kept + t > overlap_tokens or kept + t + n > max_tokens:
                    break
                carry.insert(0, prev)
                kept += t
            cur, used = carry, kept
        cur.append(s)
        used += n
    if cur:
        pieces.append(" ".join(cur))
    return pieces


def chunk_blocks(
    blocks: List[Block],
    manual_id: str,
    max_tokens: int = 200,
    overlap_tokens: int = 30,
) -> List[ManualChunk]:
    chunks: List[ManualChunk] = []
    section: List[str] = []
    buf: List[Block] = []

    def flush() -> None:
        if not buf:
            return
        # Inside a block, newlines are just PDF line wraps; a block boundary is a real break.
        text = "\n".join(_unwrap(b.text) for b in buf)
        for piece in pack_sentences(text, max_tokens, overlap_tokens):
            chunks.append(_make(manual_id, buf[0].page_no, section, "paragraph", piece, buf))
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
            # A figure without a caption has no text to search (page images are covered
            # by CLIP); vector drawings can produce hundreds of these per page.
            if caption.strip():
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
