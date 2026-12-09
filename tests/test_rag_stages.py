"""Unit tests for the pure-Python RAG stages (no Qdrant, no models)."""
from homefix.rag.answer import parse_llm, support
from homefix.rag.context import code_window
from homefix.rag.query import analyze
from homefix.rag.search import dedupe, fuse


def test_query_understanding_merges_text_photo_memory():
    q = analyze("it keeps showing this and the water won't drain", category="washer",
                photo={"error_code": "E:18", "brand": "Bosch", "description": "red E:18 on display"},
                memory="The user's washer: Bosch WAN28280GB")
    assert q.error_codes == ["E18"] and q.origin["error_code"] == "photo"
    assert q.brand == "Bosch" and q.origin["brand"] == "photo"
    assert q.model == "WAN28280GB" and q.origin["model"] == "memory"
    assert q.appliance_type == "washer" and q.origin["appliance_type"] == "category"
    assert "drain" in q.search_text and "E18" in q.search_text and "the" not in q.search_text.split()


def test_query_text_beats_photo_and_detects_appliance():
    q = analyze("My LG dishwasher shows AE4", photo={"brand": "Samsung"})
    assert q.brand == "LG" and q.appliance_type == "dishwasher" and q.error_codes == ["AE4"]


def test_follow_up_keeps_topic_of_earlier_question():
    q = analyze("still not working", follow_up='Earlier question: "Bosch dishwasher E:24". Steps already suggested: ...')
    assert q.error_codes == ["E24"] and q.brand == "Bosch"


def test_rrf_rewards_agreement_between_lanes():
    a, b, c = ({"point_id": x, "cite": x} for x in "abc")
    fused = fuse({"bm25": [a, b], "dense": [b, c], "code": []})
    assert fused[0]["point_id"] == "b"                    # ranked by both lanes
    assert fused[0]["lanes"] == {"bm25": 2, "dense": 1}


def test_dedupe_merges_sibling_manuals():
    out = dedupe([{"cite": "manual:a:p1", "text": "Clean the filter."},
                  {"cite": "manual:b:p1", "text": "clean the  FILTER"}])
    assert len(out) == 1 and out[0]["also_in"] == ["manual:b:p1"]


def test_code_window_cuts_out_other_codes():
    text = ("Issue Cause E:20-60 lights up. Heating element calcified. Descale it. "
            "E:21-30 lights up alternately. Intake opening of Zeolith container is covered. "
            "Rearrange the dishware. E:30-00 lights up. Water protection system is activated.")
    w = code_window(text, ["E21"])
    assert w.startswith("E:21-30") and "Rearrange the dishware." in w
    assert "E:20" not in w and "E:30" not in w


def test_parse_llm_tolerates_markdown_and_extracts_sources():
    p = parse_llm("**DIAGNOSIS:** Pump blocked. [S1, S2]\n1. STEP: Clean the filter [S1, S3]\n- STEP 2: Check hose (S2)\n  kinks too")
    assert p["diagnosis"] == "Pump blocked."
    assert p["steps"][0] == {"text": "Clean the filter", "sids": ["S1", "S3"]}
    assert p["steps"][1]["sids"] == ["S2"] and p["steps"][1]["text"] == "Check hose kinks too"
    assert parse_llm("DIAGNOSIS: NOT_FOUND")["not_found"]


def test_support_measures_overlap_with_cited_text():
    assert support("Clean the pump filter", ["E18: clean the drain pump filter."]) == 1.0
    assert support("Replace the motherboard", ["Clean the pump filter."]) == 0.0
