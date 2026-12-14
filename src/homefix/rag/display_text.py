"""A text message on the display instead of a code ("PRESS START", "Replace water filter"): find it in the manuals.

Normal hybrid retrieval proposes chunks; a suggestion is only made when the message's OWN words are in
the sentence (with tolerance for misread letters: "PRE5S" ~ "PRESS"). Without that check "HELLO WORLD" or
a clock would match any paragraph about displays. No language model involved.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import List, Optional

from homefix.ingestion.chunker import split_sentences
from homefix.rag.query import analyze
from homefix.rag.search import hybrid_search

_STOP = {"the", "and", "for", "your", "you", "please", "with", "from", "are", "has", "was"}
FUZZY = 0.78               # two words count as the same above this similarity
MIN_COVER = 0.66           # share of the message's words that must be in the sentence


def message_words(message: str) -> List[str]:
    """Content words; times, numbers and 1-2 letter bits are not a message."""
    ws = [w for w in re.findall(r"[a-z0-9]+", (message or "").lower()) if len(w) > 2 and re.search(r"[a-z]{2}", w)]
    return [w for w in dict.fromkeys(ws) if w not in _STOP]


def _same(a: str, b: str) -> bool:
    if a == b:
        return True
    # "filters" ~ "filter"; short words must match exactly ("door" must not match "floor")
    return min(len(a), len(b)) >= 5 and a[0] == b[0] and SequenceMatcher(None, a, b).ratio() >= FUZZY


def coverage(words: List[str], sentence: str) -> float:
    have = set(re.findall(r"[a-z0-9]+", sentence.lower()))
    return sum(any(_same(w, h) for h in have) for w in words) / len(words) if words else 0.0


def find(client, s, message: str, appliance: Optional[str], brand: Optional[str], k: int = 3) -> List[dict]:
    words = message_words(message)
    if not words:
        return []
    q = analyze(message, appliance)
    q.brand = brand or q.brand
    best = []
    for rank, c in enumerate(hybrid_search(client, s, q, "manual", k=20)["candidates"]):
        for sent in split_sentences(c.get("text") or ""):
            cov = coverage(words, sent)
            if cov < MIN_COVER or not 12 <= len(sent) <= 400:
                continue
            phrase = " ".join(words) in " ".join(re.findall(r"[a-z0-9]+", sent.lower()))
            # exact phrase first, then more of the words, then the retrieval order; shorter = more specific
            best.append(((-phrase, -cov, rank, len(sent)), c, " ".join(sent.split())))
    out, seen = [], set()
    for _, c, sent in sorted(best, key=lambda b: b[0]):
        key = re.sub(r"[^a-z]", "", sent.lower())[:60]
        if key in seen or any(o["cite"] == c["cite"] for o in out):
            continue
        seen.add(key)
        out.append({"text": sent[:220], "cite": c["cite"], "manual_name": " ".join(filter(None, [c.get("brand"), c.get("model")])),
                    "page": c["page_no"], "page_image_url": f"/pages/{c['manual_id']}/page_{int(c['page_no']):04d}.png"})
        if len(out) >= k:
            break
    return out
