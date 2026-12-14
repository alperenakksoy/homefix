"""Break the RAG / with and without RAG: switches, gold ranking and the word-support comparison."""
import pytest

from homefix.rag.gold import gold_pages, rank_of_first_hit
from homefix.rag.playground import Switches


def test_switches_choose_the_lanes():
    assert Switches().lanes == ("bm25", "dense", "code")
    assert Switches(bm25=False, code=False).lanes == ("dense",)


def test_gold_pages_respect_code_and_category():
    chunks = [{"manual_id": "a", "page_no": 1, "appliance_type": "dishwasher", "error_codes": ["E21"], "text": ""},
              {"manual_id": "b", "page_no": 2, "appliance_type": "washer", "error_codes": ["E21"], "text": ""}]
    assert gold_pages({"category": "dishwasher", "gold_codes": ["E21"]}, chunks) == {"manual:a:p1"}


def test_rank_counts_pages_and_sibling_copies():
    ranked = [{"cite": "x"}, {"cite": "x"}, {"cite": "y", "also_in": ["gold"]}]
    assert rank_of_first_hit(ranked, {"gold"}) == 2       # two chunks of page x are one result
    assert rank_of_first_hit(ranked, {"elsewhere"}) is None


def test_compare_check_judges_both_answers_the_same_way():
    pytest.importorskip("fastapi")
    from homefix.api import CompareCheckIn, rag_compare_check
    res = rag_compare_check(CompareCheckIn(
        plain_text="DIAGNOSIS: Sensor.\nSTEP: Replace the thermistor.\nSTEP: Rearrange the dishware.",
        rag_steps=["Rearrange the dishware."], passages=["Rearrange the dishware in the appliance."]))
    assert [s["support"] for s in res["steps"]] == [0.0, 1.0] and res["rag_support"] == [1.0]
