"""The RAG pipeline, one module per stage. No stage calls an LLM.

    1. query.py    Query understanding   text + photo facts + memory -> structured query
    2. search.py   Hybrid retrieval      BM25 + dense + exact error-code lane, fused with RRF
    3. rerank.py   Re-ranking            cross-encoder reads (query, chunk) pairs -> relevance
    4. context.py  Context compression   best sentences only, de-duplicated, packed into a token budget
    5. answer.py   Grounding             map [S1] citations back, drop uncited steps, score confidence

Only the GENERATION step (between 4 and 5) uses an LLM, and it sees ~500 tokens of
pre-selected evidence instead of whole chunks. The n8n workflow
`n8n/workflows/04-diagnose-rag.json` calls each stage as its own node.
"""
