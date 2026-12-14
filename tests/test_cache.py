"""Answer cache: same problem + same evidence -> same key; anything that changes the answer -> new key."""
from homefix.memory import Store
from homefix.rag.cache import cache_key

CTX = {"sources": [{"cite": "manual:bosch-x:p13", "passage": "E:21-30 Zeolith intake blocked. Remove dishware."}]}
Q = {"appliance_type": "dishwasher", "brand": "Bosch", "error_codes": ["E21"], "search_text": "E21 E 21"}


def test_same_code_and_evidence_share_a_key_whatever_the_wording():
    other_words = {**Q, "brand": "BOSCH", "search_text": "display flashing E21 help"}
    assert cache_key(Q, CTX) == cache_key(other_words, CTX)


def test_anything_that_changes_the_answer_changes_the_key():
    k = cache_key(Q, CTX)
    assert cache_key({**Q, "error_codes": ["E24"]}, CTX) != k
    assert cache_key({**Q, "follow_up": "Earlier question: ..."}, CTX) != k
    assert cache_key(Q, {"sources": [{**CTX["sources"][0], "passage": "edited manual text"}]}) != k
    # without a code, the description's words decide
    a = {**Q, "error_codes": [], "search_text": "not draining"}
    assert cache_key(a, CTX) != cache_key({**a, "search_text": "loud noise"}, CTX)
    assert cache_key(a, CTX) == cache_key({**a, "search_text": "draining not"}, CTX)


def test_store_roundtrip_ttl_and_size_limit(tmp_path):
    st = Store(tmp_path / "t.db")
    st.cache_put("k1", "DIAGNOSIS: x\nSTEP: y [S1]", max_rows=2)
    assert st.cache_get("k1", ttl_s=60) == "DIAGNOSIS: x\nSTEP: y [S1]"
    assert st.cache_get("k1", ttl_s=-1) is None          # expired
    st.cache_put("k2", "b", max_rows=2)
    st.cache_put("k3", "c", max_rows=2)
    assert st.cache_get("k1", ttl_s=60) is None          # oldest dropped
    assert st.cache_stats()["answers"] == 2
