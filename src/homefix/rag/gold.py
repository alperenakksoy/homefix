"""Gold pages of the evaluation questions: which manual pages count as a correct result.

Computed, not hand-picked (see data/eval/queries.json): every page whose payload lists the
question's error code, or whose text matches the wording of the troubleshooting entry.
Shared by scripts/eval_rag.py and the "Break the RAG" playground, so both judge the same way.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import List, Optional


def load_questions(data_dir: Path) -> List[dict]:
    return json.loads((Path(data_dir) / "eval" / "queries.json").read_text())["queries"]


def all_chunks(client, coll: str) -> List[dict]:
    pts, off = [], None
    while True:
        r, off = client.scroll(coll, limit=1000, offset=off,
                               with_payload=["manual_id", "page_no", "text", "error_codes", "appliance_type"])
        pts += [p.payload for p in r]
        if off is None:
            return pts


def gold_pages(q: dict, chunks: List[dict]) -> set:
    out = set()
    for c in chunks:
        if q.get("category") and c.get("appliance_type") != q["category"]:
            continue
        if q.get("gold_codes") and set(q["gold_codes"]) & set(c.get("error_codes") or []):
            out.add(f"manual:{c['manual_id']}:p{c['page_no']}")
        if q.get("gold_regex") and re.search(q["gold_regex"], c.get("text") or "", re.I):
            out.add(f"manual:{c['manual_id']}:p{c['page_no']}")
    return out


def cites(c: dict) -> set:
    return {c["cite"], *(c.get("also_in") or [])}


def rank_of_first_hit(ranked: List[dict], gold: set, n: int = 10) -> Optional[int]:
    pages = []                     # rank by unique PAGE, like a user reading results
    for c in ranked:
        key = frozenset(cites(c))
        if key not in pages:
            pages.append(key)
    for i, p in enumerate(pages[:n]):
        if p & gold:
            return i + 1
    return None
