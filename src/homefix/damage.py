"""Visible damage on a photo: the vision model DESCRIBES it, this code decides what it means.

The model returns a list like [{"type": "burn", "part": "plug", "detail": "melted pin", "sure": true}].
Whether something is dangerous is a rule you can read here, not the model's opinion. Dangerous damage
(burnt or exposed electrics, cracked glass) gets a fixed "stop using it" answer: no do-it-yourself steps
and no answer LLM call, like the gas rule.
"""
from __future__ import annotations

import re
from typing import List, Optional

TYPES = {  # type -> words used in sentences and as search words
    "burn": "burn marks", "exposed_wire": "exposed wires", "crack": "crack", "broken": "broken part", "leak": "leak",
    "corrosion": "rust or corrosion", "torn": "torn or worn", "blockage": "blockage", "limescale": "limescale",
    "mould": "mould", "dent": "dent", "loose": "loose or disconnected",
}
MAX_ITEMS = 3
GLASS = re.compile(r"glass|window|hob|cooktop|ceramic", re.I)
SCREEN = re.compile(r"screen|panel|lcd|led display|television|\btv\b", re.I)
ELECTRIC = re.compile(r"cord|cable|plug|socket|wire|wiring|terminal|connector|outlet|control board|circuit", re.I)


def normalize(raw) -> List[dict]:
    """Whatever the model returned -> at most MAX_ITEMS clean items; unknown types are dropped."""
    out, seen = [], set()
    for d in raw if isinstance(raw, list) else []:
        if not isinstance(d, dict):
            continue
        kind = re.sub(r"[\s\-]+", "_", str(d.get("type") or "").lower().strip())
        if kind not in TYPES:
            continue
        part = " ".join(str(d.get("part") or "").split())[:60]
        if part.lower() in ("null", "none", "unknown"):
            part = ""
        if (kind, part.lower()) in seen:
            continue
        seen.add((kind, part.lower()))
        out.append({"type": kind, "part": part, "detail": " ".join(str(d.get("detail") or "").split())[:120],
                    "sure": d.get("sure") is not False})
    return out[:MAX_ITEMS]


def words(d: dict) -> str:
    """"crack: door glass" - for people, for the search and for the prompt."""
    return f"{TYPES[d['type']]}: {d['part']}" if d["part"] else TYPES[d["type"]]


def advice(d: dict) -> Optional[dict]:
    """{"danger": bool, "text": ...} or None when there is nothing safety-related to say."""
    kind, where = d["type"], f"{d['part']} {d['detail']}"
    if kind == "burn":
        return {"danger": True, "text": "Burn marks mean something overheated. Stop using the appliance and don't touch the burnt part. "
                                        "Switch off its circuit breaker before unplugging it, and have a technician check it."}
    if kind == "exposed_wire" or (kind in ("broken", "torn", "crack", "corrosion") and ELECTRIC.search(where)):
        return {"danger": True, "text": "Damaged electrical parts can give you a shock. Don't touch them. Switch off the circuit breaker "
                                        "first, and have the part replaced by a technician. Don't tape it."}
    if kind in ("crack", "broken") and GLASS.search(where):
        return {"danger": True, "text": "Cracked glass can shatter suddenly, especially when hot. Stop using the appliance, keep children away "
                                        "and have the glass replaced."}
    if kind in ("crack", "broken") and SCREEN.search(where):
        return {"danger": False, "text": "A cracked screen can't be repaired at home. Switch the TV off and don't press on the panel; ask the "
                                         "manufacturer's service what a replacement costs."}
    if kind == "leak":
        return {"danger": False, "text": "Keep away from water near electricity: switch off the circuit breaker, then close the water tap."}
    if kind in ("torn", "broken", "crack"):
        return {"danger": False, "text": f"A damaged part ({d['part'] or 'this one'}) has to be replaced; care tips won't repair it. Don't run the "
                                         "appliance if water can escape. Ask the manufacturer's service for the original part, with your model number."}
    if kind == "mould":
        return {"danger": False, "text": "Wear gloves and air the room. Never mix cleaning products."}
    return None


def danger(items: List[dict]) -> Optional[dict]:
    """The first dangerous item with its advice, if any."""
    for d in items or []:
        a = advice(d)
        if a and a["danger"]:
            return {**d, "advice": a["text"]}
    return None
