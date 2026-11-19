"""Dual-route retrieval (preview of Phase 2, kept small so you can read it all).

Flow
  query (+ optional error code read from the photo)
    -> manuals:  hybrid (dense + sparse, RRF)  -> optional ColPali page rerank
    -> forum:    hybrid (dense + sparse, RRF), filtered to same appliance family
    -> return two separate ranked lists. The LLM sees them LABELLED, because a
       manual is authoritative and a forum post is anecdotal.
"""
from __future__ import annotations

from typing import Dict, List, Optional

from qdrant_client import QdrantClient, models

from homefix.config import Settings
from homefix.ingestion.chunker import find_error_codes
from homefix.ingestion.embedders import PageEmbedder, TextEmbedder, sparse_encode
from homefix.vectorstore.collections import V_PAGE, V_SPARSE, V_TEXT


def _filter(**kw: Optional[str]) -> Optional[models.Filter]:
    must = [models.FieldCondition(key=k, match=models.MatchValue(value=v))
            for k, v in kw.items() if v]
    return models.Filter(must=must) if must else None


def _hybrid(client, collection, dense, sparse_text, flt, limit):
    idx, val = sparse_encode(sparse_text)
    return client.query_points(
        collection,
        prefetch=[
            models.Prefetch(query=dense, using=V_TEXT, filter=flt, limit=limit * 4),
            models.Prefetch(query=models.SparseVector(indices=idx, values=val),
                            using=V_SPARSE, filter=flt, limit=limit * 4),
        ],
        query=models.FusionQuery(fusion=models.Fusion.RRF),  # rank-based, scale-free
        limit=limit, with_payload=True,
    ).points


def retrieve(client: QdrantClient, s: Settings, text: TextEmbedder, query: str, *,
             brand: Optional[str] = None, model: Optional[str] = None,
             appliance_type: Optional[str] = None, error_code: Optional[str] = None,
             page_embedder: Optional[PageEmbedder] = None, k: int = 5) -> Dict[str, list]:
    codes = [error_code] if error_code else find_error_codes(query)
    dense = text.embed([query])[0]

    manual_filter = _filter(brand=brand, model=model, appliance_type=appliance_type)
    manual_hits = _hybrid(client, s.manuals_collection, dense, query,
                          models.Filter(must=[*(manual_filter.must if manual_filter else []),
                                              models.FieldCondition(key="kind", match=models.MatchExcept(**{"except": ["page"]}))]),
                          k)
    # Boost: exact error-code payload match first (cheap, high precision)
    if codes:
        manual_hits.sort(key=lambda h: not set(codes) & set(h.payload.get("error_codes", [])))

    pages = []
    if page_embedder is not None:  # ColPali re-rank, restricted to pages we already found
        wanted = sorted({h.payload["page_no"] for h in manual_hits})
        pages = client.query_points(
            s.manuals_collection, query=page_embedder.embed_query(query), using=V_PAGE,
            query_filter=models.Filter(must=[
                models.FieldCondition(key="kind", match=models.MatchValue(value="page")),
                models.FieldCondition(key="page_no", match=models.MatchAny(any=wanted))]),
            limit=3, with_payload=True).points

    forum_hits = _hybrid(client, s.forum_collection, dense, query,
                         _filter(brand=brand, appliance_type=appliance_type), k)
    return {"manual_chunks": manual_hits, "manual_pages": pages, "forum_posts": forum_hits}
