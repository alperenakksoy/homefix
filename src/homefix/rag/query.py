"""Stage 1 - Query understanding (rules, no LLM).

Turns "my bosh dishwasher flashes E:21-30, still not fixed" + photo facts + memory
into a structured query:
    error_codes=["E21"], brand="Bosch", appliance_type="dishwasher",
    search_text="flashes E21"   (keywords for BM25: no stopwords, no brand/appliance words,
                                 those become FILTERS instead)
Every field records where it came from (text / photo / memory / category), so the
trace can show it and the answer can say "I read E18 on your display".
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Dict, Iterable, List, Optional

from homefix import damage as dmg
from homefix.ingestion.chunker import find_error_codes

COMMON_BRANDS = ["AEG", "Beko", "Bosch", "Electrolux", "Frigidaire", "GE", "Haier", "Hisense", "Hotpoint",
                 "Indesit", "Kenmore", "LG", "Maytag", "Midea", "Miele", "Panasonic", "Philips", "Samsung",
                 "Siemens", "Sony", "TCL", "Whirlpool"]

APPLIANCE_WORDS = {
    "washer": ["washing machine", "washer", "washing"],
    "dryer": ["tumble dryer", "dryer", "drier"],
    "dishwasher": ["dishwasher", "dish washer"],
    "fridge": ["refrigerator", "fridge", "freezer"],
    "tv": ["television", "tv", "smart tv"],
}

STOPWORDS = set("""a an and are as at be but by can do does doesn't dont don't for from has have help how i i'm im in is
it it's its just me my no not of on or our please shows showing still that the there this to too was what when
which why will with won't wont would you your keeps keep keeps getting get appliance machine problem error code
display issue""".split())

# Model numbers: letters+digits, 6+ chars, e.g. SHX9PCL5N, MLH25N7BWW, KDL-32WD755
MODEL_RE = re.compile(r"\b(?=[A-Z0-9-]*\d)(?=[A-Z0-9-]*[A-Z])[A-Z0-9][A-Z0-9-]{5,}\b")


# Characters a vision model (or a 7-segment display) mixes up. Both directions.
_CONFUSABLE = [("O", "0"), ("D", "0"), ("Q", "0"), ("I", "1"), ("L", "1"), ("Z", "2"), ("S", "5"),
               ("G", "6"), ("B", "8"), ("T", "7"), ("E", "F"), ("U", "0")]
_ALT: Dict[str, set] = {}
for _a, _b in _CONFUSABLE:
    _ALT.setdefault(_a, {_a}).add(_b)
    _ALT.setdefault(_b, {_b}).add(_a)


def correct_code(raw: str, known: Iterable[str]) -> Optional[str]:
    """A code read from a photo, snapped to a code that exists in the manuals.

    "E3O" -> "E30", "F21" -> "E21" (when only E21 is known), "E:21-30" -> "E21".
    Returns the code unchanged when it is already known, the ONE closest known code
    (fewest swapped characters, at most 2), or None when nothing fits or two codes fit
    equally (better no code than the wrong page)."""
    known = {k.upper() for k in known}
    found = find_error_codes(raw.upper())
    tries = found or [re.sub(r"[^A-Z0-9]", "", raw.upper())]
    for t in tries:
        if t in known:
            return t
    best: Dict[int, set] = {}
    for t in tries:
        if not 1 < len(t) <= 6:
            continue
        for k in known:
            if len(k) != len(t):
                continue
            diffs = [(a, b) for a, b in zip(t, k) if a != b]
            if len(diffs) <= 2 and all(b in _ALT.get(a, ()) for a, b in diffs):
                best.setdefault(len(diffs), set()).add(k)
    if best:
        top = best[min(best)]
        return next(iter(top)) if len(top) == 1 else None
    return (found or [None])[0]       # a well-formed code that the manuals don't list: keep it, coverage warns


@dataclass
class Query:
    question: str                       # what the user wrote (no system notes)
    search_text: str                    # keywords for BM25
    semantic_text: str                  # natural sentence for dense search + reranker
    error_codes: List[str] = field(default_factory=list)
    brand: Optional[str] = None
    model: Optional[str] = None
    appliance_type: Optional[str] = None
    follow_up: Optional[str] = None     # what was already tried
    photo_note: Optional[str] = None    # what the vision model saw (one sentence)
    message: Optional[str] = None       # a text message on the display (in English), when it shows words, not a code
    damage: List[dict] = field(default_factory=list)       # visible damage, see homefix/damage.py
    photo_read: Optional[str] = None    # the code exactly as the vision model read it, when we corrected it
    origin: Dict[str, str] = field(default_factory=dict)   # field -> text|photo|memory|category

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "Query":
        return Query(**{k: d.get(k) for k in Query.__dataclass_fields__ if k in d})


def _clean(v) -> Optional[str]:
    v = str(v or "").strip()
    return None if v.lower() in {"", "none", "null", "unknown", "n/a", "other"} else v


def _find_brand(text: str, brands: Iterable[str]) -> Optional[str]:
    for b in sorted(set(brands), key=len, reverse=True):
        if re.search(rf"\b{re.escape(b)}\b", text, re.I):
            return b
    return None


def _find_appliance(text: str) -> Optional[str]:
    for app, words in APPLIANCE_WORDS.items():
        if any(re.search(rf"\b{re.escape(w)}\b", text, re.I) for w in words):
            return app
    return None


def _find_model(text: str, codes: List[str]) -> Optional[str]:
    for m in MODEL_RE.findall(text.upper()):
        if re.sub(r"[-:]", "", m) not in codes:
            return m
    return None


def analyze(text: str, category: Optional[str] = None, photo: Optional[dict] = None,
            memory: Optional[str] = None, follow_up: Optional[str] = None,
            known_brands: Iterable[str] = (), known_codes: Optional[Dict[str, List[str]]] = None) -> Query:
    text = (text or "").strip()
    # One-shot requests use only damage the model was sure about; a confirmed list is the user's own choice.
    damage = [d for d in dmg.normalize((photo or {}).get("damage")) if d["sure"] or (photo or {}).get("confirmed")]
    photo = {k: _clean(v) for k, v in (photo or {}).items()} if photo and not photo.get("error") else {}
    brands = list(known_brands) + COMMON_BRANDS
    origin: Dict[str, str] = {}

    # Follow-up: the new message is often short ("still not draining"); the earlier
    # question carries the topic, the earlier steps must NOT be repeated.
    earlier_q = None
    if follow_up:
        m = re.search(r'Earlier question:\s*"([^"]+)"', follow_up)
        earlier_q = m.group(1) if m else None
    topic = f"{text} {earlier_q or ''}".strip()

    codes = find_error_codes(topic)
    if codes:
        origin["error_code"] = "text"

    brand = _find_brand(topic, brands)
    if brand:
        origin["brand"] = "text"
    elif photo.get("brand"):
        brand, origin["brand"] = photo["brand"], "photo"
    elif memory and _find_brand(memory, brands):
        brand, origin["brand"] = _find_brand(memory, brands), "memory"

    model = _find_model(topic, codes)
    if model:
        origin["model"] = "text"
    elif photo.get("model"):
        model, origin["model"] = photo["model"].upper(), "photo"
    elif memory and _find_model(memory, codes):
        model, origin["model"] = _find_model(memory, codes), "memory"

    appliance = _clean(category)
    if appliance:
        origin["appliance_type"] = "category"
    elif _find_appliance(topic):
        appliance, origin["appliance_type"] = _find_appliance(topic), "text"
    elif photo.get("appliance_type"):
        appliance, origin["appliance_type"] = photo["appliance_type"].lower(), "photo"

    # The code on the photo, checked against the codes in this appliance's manuals
    photo_read = None
    if photo.get("error_code"):
        raw = photo["error_code"]
        if photo.get("confirmed"):     # the user checked (or typed) it: use it as is
            c = (find_error_codes(raw.upper()) or [re.sub(r"[^A-Z0-9]", "", raw.upper())])[0] or None
        elif known_codes is not None:
            pool = known_codes.get(appliance, []) if appliance else [c for v in known_codes.values() for c in v]
            c = correct_code(raw, pool)
        else:
            c = (find_error_codes(raw.upper()) or [re.sub(r"[\s:\-]", "", raw.upper())])[0]
        if c and c not in codes:
            origin["error_code"] = ("text + photo" if codes else "photo") + (", confirmed" if photo.get("confirmed") else "")
            codes.append(c)
            if c != re.sub(r"[^A-Z0-9]", "", raw.upper()) and c not in find_error_codes(raw.upper()):
                photo_read = raw
                origin["error_code"] += f" (read as {raw})"
        elif not c:                    # read something that matches no code: say so, search without it
            photo_read = raw

    # Keywords for BM25: brand/appliance are filters, stopwords are noise, codes are gold.
    drop = STOPWORDS | {w.lower() for w in (brand or "").split()} | \
        {w for ws in APPLIANCE_WORDS.get(appliance or "", []) for w in ws.lower().split()}
    words = [w for w in re.findall(r"[A-Za-z0-9:\-']+", topic)
             if w.lower() not in drop and not find_error_codes(w) and len(w) > 1]
    # Codes in two spellings: canonical "E21", and split "E 21" like BM25 tokenises a printed "E:21-30".
    split_codes = [" ".join(re.findall(r"[A-Za-z]+|\d+", c)) for c in codes]
    search_text = " ".join(dict.fromkeys(words + codes + split_codes)) or topic
    semantic = topic + (f" (error code {', '.join(codes)})" if codes and not find_error_codes(text) else "")
    # Words on the display and visible damage are what the user would otherwise have typed.
    message = photo.get("message_en") or photo.get("message")
    seen = [x for x in (message, photo.get("manual_hint"), *(dmg.words(d).replace(":", "") for d in damage)) if x]
    if seen:
        extra = " ".join(w for w in re.findall(r"[A-Za-z0-9\-']+", " ".join(seen)) if w.lower() not in STOPWORDS and len(w) > 1)
        search_text = " ".join(dict.fromkeys(f"{'' if not (words or codes) else search_text} {extra}".split()))
        semantic = ". ".join(filter(None, [semantic, *seen]))
    elif photo.get("description"):
        semantic += f" {photo['description']}"

    return Query(question=text or (earlier_q or ""), search_text=search_text, semantic_text=semantic.strip(),
                 error_codes=codes, brand=brand, model=model, appliance_type=appliance,
                 follow_up=(follow_up or None) and follow_up[:700], photo_note=photo.get("description"), photo_read=photo_read,
                 message=message, damage=damage,
                 origin=origin)
