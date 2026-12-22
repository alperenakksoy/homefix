"""Unit tests for the pure-Python RAG stages (no Qdrant, no models)."""
from homefix.rag.answer import evidence, parse_llm, support
from homefix.rag.context import build_context, code_window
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


def _chunk(page, text, codes=(), relevance=0.9):
    return {"source": "manual", "cite": f"manual:b:p{page}", "manual_id": "b", "page_no": page, "brand": "Bosch", "model": "B1",
            "section_path": ["Troubleshooting"], "kind": "paragraph", "text": text, "error_codes": list(codes),
            "exact_code": "E21" in codes, "relevance": relevance, "score": relevance}


E21_ENTRY = _chunk(47, "E:21-30 lights up alternately. Intake opening is covered. Rearrange the dishware.", ["E21"], 0.3)
# The real layout: the code range is in the middle of the chunk, the steps follow several sentences later.
OTHER_CODE = _chunk(42, "A different error code appears in the display window. E:01-00 to E:90-10 There is a technical issue. "
                        "Press the button. Wait at least 2 minutes. Pull out the power cord plug and contact customer service. "
                        "Dishwasher error code display: switch the appliance on.", ["E01", "E90"])
WARRANTY = _chunk(67, "The warranty excludes defects of the dishwasher that are not the direct fault of Bosch.")
FOOTER = _chunk(51, "Troubleshooting en-us 51")
WATER = _chunk(30, "Water remains at the bottom of the appliance. Clean the filters.")


def _pages(q, *chunks):
    return [s["page_no"] for s in build_context(q, list(chunks), [], 600, "lexical")["sources"]]


def test_only_the_entry_of_the_users_code_when_that_is_all_we_know():
    photo = {"error_code": "E21", "brand": "Bosch", "description": "A Bosch dishwasher display showing error code E21.",
             "confirmed": True}
    for q in (analyze("", "dishwasher", photo=photo),
              analyze("What does this error code mean and how do I fix it?", "dishwasher", photo=photo),
              analyze("My Bosch dishwasher shows E21", "dishwasher")):
        assert _pages(q, OTHER_CODE, E21_ENTRY, WARRANTY, FOOTER, WATER) == [47]


def test_other_passages_stay_when_the_user_describes_more_than_the_code():
    q = analyze("Bosch dishwasher shows E21 and there is water at the bottom", "dishwasher")
    assert set(_pages(q, OTHER_CODE, E21_ENTRY, WARRANTY, FOOTER, WATER)) == {47, 30}
    q = analyze("Bosch dishwasher error E21, is this covered by the warranty?", "dishwasher")
    assert set(_pages(q, OTHER_CODE, E21_ENTRY, WARRANTY, FOOTER)) == {47, 67}


def test_a_code_without_its_own_entry_still_gets_the_general_advice():
    assert 42 in _pages(analyze("Bosch dishwasher shows E45", "dishwasher"), OTHER_CODE)


def test_pages_that_only_vaguely_look_like_the_photo_are_not_sources():
    page = {"manual_id": "b", "brand": "Bosch", "model": "B1"}
    source = {**E21_ENTRY, "passage": "E:21-30 Rearrange the dishware."}
    manual, _ = evidence([source], [{**page, "page_no": 1, "similarity": 0.589}, {**page, "page_no": 47, "similarity": 0.57},
                                    {**page, "page_no": 28, "similarity": 0.88}])
    assert [(e["page"], e["matched_by"]) for e in manual] == [(47, "text"), (28, "image")]
