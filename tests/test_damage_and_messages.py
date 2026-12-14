"""Damage on a photo (rules decide the danger) and text messages on a display."""
from homefix import damage as dmg
from homefix.rag.answer import build_response
from homefix.rag.display_text import coverage, message_words
from homefix.rag.query import analyze


def test_model_output_is_cleaned():
    raw = [{"type": "Exposed wire", "part": "cord"}, {"type": "ghost", "part": "x"}, "text", {"type": "dent", "part": None, "sure": False}]
    assert [(d["type"], d["part"], d["sure"]) for d in dmg.normalize(raw)] == [("exposed_wire", "cord", True), ("dent", "", False)]
    assert dmg.normalize(None) == [] and dmg.normalize("crack") == []


def test_rules_decide_what_is_dangerous():
    one = lambda t, p: dmg.danger(dmg.normalize([{"type": t, "part": p}]))
    assert one("burn", "plug") and one("torn", "power cord") and one("corrosion", "plug pins") and one("crack", "oven door glass")
    assert not one("crack", "TV screen") and not one("torn", "door seal") and not one("dent", "side panel")


def test_dangerous_damage_never_gets_steps():
    q = analyze("it stopped working", "washer", {"damage": [{"type": "burn", "part": "plug"}]})
    res = build_response({"query": q.to_dict(), "context": {"sources": [], "tokens": {}}, "trace": []}, None, llm_skipped=True)
    assert res["answer_mode"] == "danger" and res["steps"] == [] and "burn" in res["diagnosis"]
    assert "technician" in res["safety_note"]


def test_unsure_damage_counts_only_when_the_user_confirms_it():
    d = [{"type": "torn", "part": "door seal", "sure": False}]
    assert analyze("", "washer", {"damage": d}).damage == []
    q = analyze("", "washer", {"damage": d, "confirmed": True})
    assert q.damage and "seal" in q.search_text


def test_message_becomes_the_query():
    q = analyze("", "fridge", {"message": "Wasserfilter wechseln", "message_en": "Replace water filter"})
    assert q.message == "Replace water filter" and "filter" in q.search_text and not q.error_codes


def test_message_match_needs_its_own_words():
    w = message_words("PRE5S START")
    assert coverage(w, "Press START once and close the door.") == 1.0       # misread S as 5
    assert coverage(message_words("HELLO WORLD"), "The display shows information") == 0
    assert message_words("12:45") == []


def test_torn_part_is_told_to_be_replaced():
    a = dmg.advice(dmg.normalize([{"type": "torn", "part": "door seal"}])[0])
    assert not a["danger"] and "replaced" in a["text"]
