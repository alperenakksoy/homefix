"""Live suggestions and coverage, computed from the manuals that are actually indexed (no LLM).

Two problems this solves:
  1. Users ask about a device we have no manual for and get a vague "not found". Before searching,
     `coverage()` says what will be searched and warns: "No LG dishwasher manual: answers will come
     from similar models", "No microwave manuals yet", "E:99 isn't in any dishwasher manual".
  2. Users don't know what they can ask. `build_bank()` extracts the SYMPTOMS listed in the
     troubleshooting sections of the indexed manuals ("Water is not draining", "E:92-40 lights up
     alternately") so the page can suggest real, answerable questions as the user types.

Symptom extraction is rules: a phrase from a troubleshooting table cell or sentence counts if it is
short, describes an outcome the user can see (won't drain, not dry, lights up, leak, noise, error
code ...) and is not an instruction ("Check the fuse ...") or a fragment cut by a line break.
"""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Dict, Iterable, List, Optional

from homefix.ingestion.chunker import find_error_codes, split_sentences
from homefix.rag.query import COMMON_BRANDS

TROUBLE = re.compile(r"troubleshoot|problem|symptom|issue|before you call|error|solving", re.I)
OUTCOME = re.compile(
    r"lights? up|not (dry|draining|drain|clean|start|heat|spinning|agitating|cool|cold|turn|work|working|being made)|"
    r"does not (start|heat|turn|drain|dry|work|make|run|fill)|won'?t|still wet|\bwet\b|damp|leak|nois|smell|odou?r|"
    r"\bstops\b|static|wrinkl|shrink|frost|too warm|ice is not|no (sound|picture|signal|power)|stripe|overflow|"
    r"foam|suds|white coating|spots|residue|error code|technical error|too long|vibrat", re.I)
NOT_A_SYMPTOM = re.compile(r"^(check|avoid|be |contact|change|connect|close|disconnect|do |divide|dry |insert|if |for |after|"
                           r"before|use|make|clean|press|remove|turn|set |see |select|adjust|ensure|open|wait|run|call|"
                           r"unplug|reset|place|load|add|try|confirm|let|keep|refer|indicate|prevent|reduce|english|"
                           r"wash time|not an error|error codes|this|the |a |an |it |you|your|note)", re.I)
CUT_OFF = re.compile(r"\b(to|the|a|an|or|and|of|is|are|at|in|on|for|with|from|not|does|be|by|your|but)$", re.I)

# Appliances people ask about that may have no category/manual here.
OTHER_APPLIANCES = ["microwave", "oven", "stove", "cooktop", "hob", "air conditioner", "boiler", "water heater",
                    "coffee machine", "espresso machine", "vacuum", "kettle", "toaster", "range hood", "heat pump"]


def _phrases(text: str) -> Iterable[str]:
    for row in (text or "").split("\n"):
        for cell in row.split("|"):
            for s in split_sentences(cell):
                s = re.sub(r"\s+", " ", s).strip(" ﻿•▶-–:;,.")
                # Bosch tables: "Issue Cause and troubleshooting E:21-30 lights up ..." -> the issue itself
                s = re.sub(r"^(issue\s+)?cause and troubleshooting\s+", "", s, flags=re.I)
                words = s.split()
                if not (2 <= len(words) <= 9) or len(s) > 60 or not re.match(r"^[A-Z]", s):
                    continue
                if NOT_A_SYMPTOM.match(s) or CUT_OFF.search(s) or not OUTCOME.search(s):
                    continue
                if re.search(r"\d{3,}|page|section|manual|[()]", s, re.I) and not find_error_codes(s):
                    continue
                yield s


def build_bank(chunks: Iterable[dict]) -> dict:
    """chunks: payloads of the manuals collection. Returns symptoms + error codes per appliance."""
    symptoms: Dict[str, dict] = {}
    codes: Dict[str, set] = defaultdict(set)
    for d in chunks:
        app = d.get("appliance_type") or "other"
        codes[app].update(d.get("error_codes") or [])
        head = " ".join(d.get("section_path") or []) + " " + (d.get("text") or "")[:200]
        if not TROUBLE.search(head):
            continue
        for s in _phrases(d.get("text") or ""):
            e = symptoms.setdefault(s.lower(), {"text": s, "appliance_type": app, "manuals": set(), "brands": set()})
            e["manuals"].add(d.get("manual_id"))
            e["brands"].add(d.get("brand") or "")
    items = [{**e, "manuals": sorted(e["manuals"]),
              "brands": sorted(b for b in e["brands"] if b and not b.lower().startswith("unknown"))} for e in symptoms.values()]
    items.sort(key=lambda e: (-len(e["manuals"]), e["text"]))
    return {"symptoms": items, "codes": {k: sorted(v) for k, v in codes.items()}}


_WORD = re.compile(r"[a-z0-9:]+")
# "won't", "doesn't", "isn't", "can't", "no" all mean "not" for matching ("won" = someone typing "won't")
_NEG = re.compile(r"\b(won'?t?|wont|doesn'?t|isn'?t|aren'?t|can'?t|cannot|don'?t|didn'?t|does not|do not|is not|no)\b")


def _words(text: str) -> List[str]:
    return _WORD.findall(_NEG.sub(" not ", text.lower()))


def _score(q_words: List[str], text: str) -> float:
    words = _words(text)
    score = 0.0
    for i, qw in enumerate(q_words):
        last = i == len(q_words) - 1
        if any(w == qw for w in words):
            score += 1
        elif last and any(w.startswith(qw) for w in words):          # typing in progress
            score += 0.8
        elif len(qw) > 3 and any(qw[:4] == w[:4] for w in words):     # drain ~ draining
            score += 0.6
    return score


def iter_pad(items: List[dict], n: int) -> List[Optional[dict]]:
    return (items + [None] * n)[:n]


STOP = {"my", "the", "a", "an", "is", "are", "was", "were", "be", "been", "it", "its", "and", "or", "of", "to", "in",
        "on", "with", "after", "when", "very", "so", "shows", "showing", "has", "have", "i", "keeps", "still"}


def suggestions(bank: dict, q: str, category: Optional[str], k: int = 6) -> List[dict]:
    from homefix.rag.query import APPLIANCE_WORDS, _find_appliance
    app = category or _find_appliance(q or "")              # "my washer ..." -> washer suggestions only
    pool = [e for e in bank["symptoms"] if not app or e["appliance_type"] == app]
    app_words = {w for ws in APPLIANCE_WORDS.get(app or "", []) for w in ws.split()}
    q_words = [w for w in _words(q or "") if w not in STOP and w not in app_words]
    if q_words:
        scored = sorted(((_score(q_words, e["text"]), e) for e in pool), key=lambda x: -x[0])
        best = scored[0][0] if scored else 0
        pool = [e for sc, e in scored if sc >= max(0.8, 0.6 * best)]   # drop matches on "not" alone
    else:                                            # nothing typed yet: alternate brands so all manuals show up
        lanes: Dict[str, List[dict]] = defaultdict(list)
        for e in pool:
            lanes[(e["brands"] or ["?"])[0]].append(e)
        pool = [e for group in zip(*[iter_pad(v, k) for v in lanes.values()]) for e in group if e]
    seen, out = set(), []
    for e in pool:                                   # one suggestion per wording, varied brands first
        key = e["text"].lower()
        if key in seen:
            continue
        seen.add(key)
        out.append({"text": e["text"], "appliance_type": e["appliance_type"], "brands": e["brands"],
                    "manuals": len(e["manuals"])})
        if len(out) >= k:
            break
    return out


def coverage(manuals: List[dict], categories: List[dict], q: str, category: Optional[str],
             known_codes: Dict[str, List[str]]) -> List[dict]:
    """Notices about what will be searched. level: ok | info | warn | missing."""
    from homefix.rag.query import _find_appliance, _find_brand

    labels = {c["id"]: c["label"] for c in categories}
    notes: List[dict] = []
    text = q or ""
    typed_app = _find_appliance(text)
    app = category or typed_app
    if category and typed_app and typed_app != category:
        notes.append({"level": "warn", "text": f"You picked {labels.get(category, category)}, but wrote about a "
                                               f"{labels.get(typed_app, typed_app).lower()}. Switch category?",
                      "action": {"category": typed_app}})
    other = next((a for a in OTHER_APPLIANCES if re.search(rf"\b{a}s?\b", text, re.I)), None)
    if other and not category:
        notes.append({"level": "missing", "text": f"There are no {other} manuals yet. Add one under Others to get "
                                                   f"answers from the official manual."})
        return notes
    pool = [m for m in manuals if not app or m["appliance_type"] == app]
    name = labels.get(app, app or "appliance").lower() if app else "appliance"
    if app and not pool:
        notes.append({"level": "missing", "text": f"No {name} manuals yet. Answers can only come from community posts "
                                                   f"until you add the manual."})
        return notes
    brands = sorted({m["brand"] for m in pool if m.get("brand")})
    brand = _find_brand(text, brands + COMMON_BRANDS)
    if brand and not any(m.get("brand", "").lower() == brand.lower() for m in pool):
        notes.append({"level": "warn", "text": f"No {brand} {name} manual here. Answers will come from similar models "
                                               f"({', '.join(brands[:4])}) and may not match yours exactly."})
    elif brand:
        models = [m["name"] for m in pool if m.get("brand", "").lower() == brand.lower()]
        notes.append({"level": "ok", "text": f"Searching your {brand} manual{'s' if len(models) > 1 else ''}: "
                                             f"{', '.join(models[:3])}{'…' if len(models) > 3 else ''}."})
    elif app:
        counts = defaultdict(int)
        for m in pool:
            b = m.get("brand") or ""
            counts["other" if not b or b.lower().startswith("unknown") else b] += 1
        notes.append({"level": "info", "text": f"Searching {len(pool)} {name} manual{'s' if len(pool) > 1 else ''}: "
                                               + ", ".join(f"{b}{f' ×{n}' if n > 1 else ''}" for b, n in counts.items()) + "."})
    for code in find_error_codes(text):
        pool_codes = set(known_codes.get(app, [])) if app else {c for v in known_codes.values() for c in v}
        if code not in pool_codes:
            notes.append({"level": "warn", "text": f"Error code {code} doesn't appear in any {name} manual here; "
                                                   f"the answer may rely on similar codes or community posts."})
    return notes
