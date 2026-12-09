"""Live suggestions + coverage notices (pure functions, no Qdrant)."""
from homefix.suggest import build_bank, coverage, suggestions

CHUNKS = [
    {"manual_id": "midea-w", "brand": "Midea", "appliance_type": "washer", "section_path": ["Troubleshooting"],
     "error_codes": ["E30"],
     "text": "Problem | Possible Cause | What To Do\nNot draining | Pump clogged | Check the drain hose.\n"
             "Washer stops | Load is out of balance | Redistribute the load\nE30 | Door is not closed properly | Close the door"},
    {"manual_id": "bosch-d", "brand": "Bosch", "appliance_type": "dishwasher", "section_path": ["Troubleshooting"],
     "error_codes": ["E21"],
     "text": "Issue Cause and troubleshooting E:21-30 lights up alternately. Intake opening is covered. "
             "▶Rearrange the dishware. Dishware is not dry. Too little rinse aid. ▶Add rinse aid."},
    {"manual_id": "bosch-d", "brand": "Bosch", "appliance_type": "dishwasher", "section_path": ["Cleaning"],
     "error_codes": [], "text": "Water is not draining from the sink. Clean the filters monthly."},
]
MANUALS = [{"name": "Midea MLH25", "brand": "Midea", "appliance_type": "washer"},
           {"name": "Bosch SHX9", "brand": "Bosch", "appliance_type": "dishwasher"}]
CATS = [{"id": "washer", "label": "Washing machine"}, {"id": "dishwasher", "label": "Dishwasher"},
        {"id": "fridge", "label": "Fridge"}]


def test_bank_keeps_symptoms_not_instructions_or_causes():
    texts = {e["text"] for e in build_bank(CHUNKS)["symptoms"]}
    assert {"Not draining", "Washer stops", "E:21-30 lights up alternately", "Dishware is not dry"} <= texts
    assert not any(t.startswith(("Check", "Rearrange", "Add", "Clean")) for t in texts)
    assert "Water is not draining from the sink" not in texts           # not a troubleshooting section


def test_suggestions_follow_typing_and_appliance():
    bank = build_bank(CHUNKS)
    assert [s["text"] for s in suggestions(bank, "washer wont drain", None)] == ["Not draining"]
    assert all(s["appliance_type"] == "dishwasher" for s in suggestions(bank, "", "dishwasher"))


def test_coverage_warns_about_missing_brand_device_and_code():
    codes = build_bank(CHUNKS)["codes"]
    notes = coverage(MANUALS, CATS, "My LG dishwasher shows E99", None, codes)
    assert [n["level"] for n in notes] == ["warn", "warn"]
    assert "No LG dishwasher manual" in notes[0]["text"] and "E99" in notes[1]["text"]
    assert coverage(MANUALS, CATS, "microwave sparks", None, codes)[0]["level"] == "missing"
    assert coverage(MANUALS, CATS, "fridge too warm", "fridge", codes)[0]["level"] == "missing"
    assert coverage(MANUALS, CATS, "Bosch dishwasher", None, codes)[0]["level"] == "ok"
