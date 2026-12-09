"""End-to-end with in-memory Qdrant + offline encoders: ingest -> every RAG stage -> grounded answer."""
from pathlib import Path

import pytest

qdrant_client = pytest.importorskip("qdrant_client")
from qdrant_client import QdrantClient

from homefix.config import Settings
from homefix.crawlers.forum import load_sample
from homefix.ingestion.chunker import chunk_blocks
from homefix.ingestion.embedders import HashingEmbedder
from homefix.rag.answer import build_response
from homefix.rag.context import build_context
from homefix.rag.query import analyze
from homefix.rag.rerank import rerank
from homefix.rag.search import hybrid_search
from homefix.schemas import Block, ManualMeta
from homefix.vectorstore.collections import ensure_collections
from homefix.vectorstore.store import upsert_chunks, upsert_forum

SAMPLE = Path(__file__).resolve().parents[1] / "data/sample/forum_posts.json"
BB = (0, 0, 1, 1)


@pytest.fixture()
def env():
    s = Settings(text_dim=256, text_embedder="hashing", sparse_encoder="hashing", reranker="lexical",
                 manuals_collection="m_test", forum_collection="f_test")
    client, emb = QdrantClient(":memory:"), HashingEmbedder(256)
    ensure_collections(client, s)
    meta = ManualMeta("bosch-wan28", "Bosch", "WAN28", "washer")
    chunks = chunk_blocks([
        Block(1, BB, "Troubleshooting", "heading"),
        Block(1, BB, "E17 water supply tap closed. Open the tap. E18 drain pump blocked. "
                     "Clean the pump filter. E23 water in base. Call customer service.", "paragraph"),
        Block(2, BB, "Spin speed can be set to 1400 rpm.", "paragraph"),
    ], meta.manual_id)
    upsert_chunks(client, s, meta, chunks, emb)
    upsert_forum(client, s, load_sample(SAMPLE), emb)
    import homefix.ingestion.embedders as E      # hybrid_search builds the embedder from settings
    E._cache["text:hashing:256"] = emb
    return client, s


def test_dual_retrieval_with_code_lane(env):
    client, s = env
    q = analyze("My Bosch washer shows E18 and won't drain", category="washer")
    man = hybrid_search(client, s, q, "manual")
    assert man["candidates"][0]["exact_code"] and "E18" in man["candidates"][0]["error_codes"]
    assert man["lanes"]["code"] >= 1 and man["filter"] == "washer + Bosch"
    forum = hybrid_search(client, s, q, "forum")
    assert forum["candidates"] and all(c["brand"] == "Bosch" for c in forum["candidates"])
    assert forum["candidates"][0]["site"] == "reddit"          # payload "source" kept as "site"


def test_pipeline_compresses_and_grounds(env):
    client, s = env
    q = analyze("My Bosch washer shows E18 and won't drain", category="washer")
    man = rerank(q, hybrid_search(client, s, q, "manual")["candidates"], "lexical")
    forum = rerank(q, hybrid_search(client, s, q, "forum")["candidates"], "lexical")
    ctx = build_context(q, man, forum, budget=300, method="lexical")

    s1 = ctx["sources"][0]
    assert s1["how"] == "code window"
    assert "E18 drain pump blocked" in s1["passage"] and "E17" not in s1["passage"] and "E23" not in s1["passage"]
    assert ctx["tokens"]["context"] <= 300 and ctx["enough_evidence"]

    state = {"query": q.to_dict(), "context": ctx, "input": {}, "trace": []}
    llm = ("DIAGNOSIS: The drain pump is blocked.\n"
           "STEP: Clean the pump filter. [S1]\n"
           "STEP: Replace the whole motherboard. [S9]\n"      # invented source -> dropped
           "STEP: Unplug the washer first.")                   # safety step, kept without source
    r = build_response(state, llm)
    assert [st["text"] for st in r["steps"]] == ["Clean the pump filter.", "Unplug the washer first."]
    assert r["steps"][0]["citations"] == ["manual:bosch-wan28:p1"]
    assert r["confidence"] > 0.4 and r["answer_mode"] == "llm"


def test_llm_failure_falls_back_to_extractive_answer(env):
    client, s = env
    q = analyze("Bosch washer E18", category="washer")
    man = rerank(q, hybrid_search(client, s, q, "manual")["candidates"], "lexical")
    ctx = build_context(q, man, [], budget=300, method="lexical")
    r = build_response({"query": q.to_dict(), "context": ctx, "input": {}, "trace": []}, None, "429 rate limited")
    assert r["answer_mode"] == "extractive"
    assert r["steps"] and r["steps"][0]["citations"] == ["manual:bosch-wan28:p1"]
    assert "pump" in r["steps"][0]["text"]
