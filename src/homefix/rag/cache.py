"""Answer cache: the same problem with the same evidence gets the same answer, without a new LLM call.

Why it is safe: the key is built from what DECIDES the answer, after retrieval and compression:
    appliance + brand + error codes (or the keywords, when there is no code) + follow-up
    + the exact passages that would be sent to the LLM.
It hits when a question resolves to the same evidence: the same question again, the same clicked
suggestion, the same confirmed photo. Different wording usually makes stage 4 pick slightly different
sentences, and then the key differs (measured: "Bosch dishwasher E21?" vs "my bosch display flashes
E21"). A re-indexed or edited manual changes the passages too, so an old answer is never reused for
new evidence. The cached text is still the RAW model output: stage 6 grounds it
again against the current sources, like a fresh answer.

Why it matters: the free Groq tier allows ~1,000 requests a day. In a class demo many people ask
about the same few codes; each repeat costs 0 tokens and ~0 s instead of one LLM call.
"""
from __future__ import annotations

import hashlib
import json
import re

TTL_S = 14 * 24 * 3600     # two weeks: long enough for a semester demo, short enough to pick up prompt changes
MAX_ROWS = 2000


def cache_key(query: dict, context: dict) -> str:
    codes = sorted(query.get("error_codes") or [])
    parts = {
        "appliance": (query.get("appliance_type") or "").lower(),
        "brand": (query.get("brand") or "").lower(),
        "codes": codes,
        # Without a code the wording is the problem description: keep its keywords (order-free)
        "words": [] if codes else sorted(set(re.findall(r"[a-z0-9]+", (query.get("search_text") or "").lower()))),
        "seen": [query.get("message"), [(d["type"], d["part"]) for d in query.get("damage") or []]],
        "follow_up": query.get("follow_up") or "",
        "passages": [(s.get("cite"), s.get("passage")) for s in context.get("sources") or []],
    }
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:32]
