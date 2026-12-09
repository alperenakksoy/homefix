"""Token counting: the unit the LLM reads (and a cloud provider bills and rate-limits).

LEARN: chunk vs token
  * A TOKEN is the LLM's unit of text (~4 characters / ~0.75 English words).
    Free cloud tiers limit tokens per minute/day, so tokens are our budget.
  * A CHUNK is OUR unit of retrieval: a self-contained piece of a manual
    (one troubleshooting entry, one table, one section paragraph) that is
    embedded, indexed and returned as a whole.
  We size chunks IN TOKENS (so the budget maths is exact) but we cut them at
  MEANING boundaries (headings, sentences, whole tables), never mid-sentence:
  a fixed token window would split "E:21 ... Rearrange the dishware" in half.

The exact tokenizer depends on the LLM; cl100k_base (tiktoken) is a close proxy
for current Llama/GPT-class models. Without tiktoken we fall back to chars/4.
"""
from __future__ import annotations

from functools import lru_cache


@lru_cache(maxsize=1)
def _encoder():
    try:
        import tiktoken
        return tiktoken.get_encoding("cl100k_base")
    except Exception:  # not installed / offline: use the heuristic
        return None


def count_tokens(text: str) -> int:
    if not text:
        return 0
    enc = _encoder()
    if enc is not None:
        return len(enc.encode(text, disallowed_special=()))
    return max(1, (len(text) + 3) // 4)
