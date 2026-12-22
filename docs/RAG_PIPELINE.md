# How HomeFix does RAG

**In one sentence:** the answer is built from passages that a retrieval algorithm finds, checks and trims
in the official manuals. The LLM is used once, at the end, to turn about 300 tokens of selected evidence into
readable steps. Code then checks every step against that evidence.

The design goal is that **the algorithm does the heavy lifting**: the system still answers (extractively)
when the LLM is down or rate-limited, and it doesn't call the LLM at all when there is no evidence.

```
OFFLINE (indexing, scripts/reindex.py)
  manual PDF ─► English pages ─► blocks (heading / paragraph / table / figure+caption)
            ─► chunks: sentence-aligned, ≤ 200 tokens, 30-token overlap, tables never split
            ─► per chunk: BM25 sparse vector + bge-small dense vector + payload
                          {manual_id, brand, model, appliance_type, page_no, section_path, error_codes}
            ─► Qdrant collection manuals_v2            (community posts: forum_v2)
  page images ─► CLIP vectors ─► Qdrant manual_pages   (photo → similar page)

ONLINE (per question, n8n workflow 04, one node per stage)
  photo? ─► CLIP image search ─► vision LLM reads error code / brand from photo + best page
  1 Understand   rules: error codes, brand, model, appliance; keyword + semantic query     (no LLM)
  2 Retrieve     3 lanes (BM25 · dense · exact error code) per filter level, fused by RRF  (no LLM)
  3 Rerank       cross-encoder relevance 0..1, rank fused with retrieval rank              (no LLM)
  4 Compress     code window / best sentences, dedupe, 600-token budget, [S1]…[S6]          (no LLM)
     └─ no relevant evidence ─► answer "not found", 0 LLM tokens
  5 Generate     ONE LLM call: short system prompt + question + sources                    (LLM)
  6 Ground       map [S#] → manual page, drop unsupported steps, confidence from scores    (no LLM)
     └─ LLM failed ─► extractive answer: the selected manual sentences are the steps
```

Code: `src/homefix/rag/` (one module per stage), served by `src/homefix/api.py` as `/rag/analyze`,
`/rag/retrieve`, `/rag/rerank`, `/rag/context` and `/rag/answer`. Each n8n node calls one of them, so you can
open any node in n8n and see exactly what that stage produced.

## Why chunks, and why sized in tokens?

- A **token** is the LLM's unit: about 4 characters. Free cloud tiers limit **tokens per minute and per day**,
  so tokens are the budget.
- A **chunk** is *our* unit of **retrieval**: a piece of a manual that is embedded, indexed, found and cited
  as a whole. We can't search "by token": one token carries no meaning, and a fixed token window would cut
  "E:21-30 lights up… ▶ Rearrange the dishware" in half.

So chunks are **measured in tokens** (≤ 200, so the budget maths is exact) but **cut at meaning boundaries**:
headings start new chunks, tables are never split, figures stay with their captions, and paragraphs are packed
**sentence by sentence**. The 30-token overlap repeats the last sentence of a chunk at the start of the next, so a
fix that spans a boundary is still found.

Chunk size is a trade-off. Small chunks are precise to retrieve but lose context; big chunks keep context but
bring noise and cost tokens. We retrieve **chunks** (good recall), then send the LLM only the **sentences**
that matter (stage 4).

## Where the data is stored

| Store | What | Why |
|---|---|---|
| Qdrant `manuals_v2` | 3,108 manual chunks: BM25 vector + 384-d dense vector + payload | hybrid search plus exact filters (brand, appliance, error code) |
| Qdrant `forum_v2` | community posts (Reddit / iFixit / YouTube) | anecdotal evidence, kept separate from official manuals |
| Qdrant `manual_pages` | 922 CLIP vectors, one per page image | multimodal: photo → page that looks like it |
| `data/pages/` | rendered page PNGs | shown as evidence in the UI |
| SQLite `data/homefix.db` | history + "my appliances" memory | context for follow-ups, not retrieval |

The v1 collections (`manuals`, `forum_posts`) are kept as the baseline for the evaluation.

## How retrieval works

1. **Query understanding (rules).** `"my bosch dishwasher flashes E:21-30"` →
   `error_codes=[E21]`, `brand=Bosch`, `appliance=dishwasher`, keywords `"flashes E21"`.
   `E:24`, `E-24` and `E24` normalise to the same code at index and query time.
   Facts can come from the text, the photo, or the user's remembered appliance; the trace says which.
2. **Hybrid retrieval.** Three ranked lists:
   **BM25** for exact words (stemmed: "draining" = "drain"), **dense** for meaning ("won't drain" ≈ "water
   remains in the tub"), and an **error-code lane** that filters on the `error_codes` payload, because embeddings
   can't tell E21 from E12. They are fused with **Reciprocal Rank Fusion**: `score = Σ w / (60 + rank)`. RRF
   uses only ranks, so BM25 scores and cosine similarities never need a common scale. The error-code lane gets
   weight 2. Filters (appliance + brand) are applied inside each lane and relaxed step by step if too few hits
   come back. Identical text from sibling manuals (five Bosch dishwashers share one troubleshooting chapter)
   is merged into one candidate.
3. **Rerank.** A cross-encoder (MiniLM, 22M parameters, CPU) reads *question + chunk together* and outputs a
   relevance from 0 to 1. Its rank is fused with the retrieval rank; on its own it ordered worse (see results).
4. **Compression.** For each relevant chunk, keep only:
   - the **code window** (from the user's code to the next different code), or
   - the **best sentences**, scored by the same cross-encoder, plus the sentence after the best one, which is
     usually the fix.

   When the manual's entry for the user's code was found, any other passage must earn its place: chunks about
   *other* codes are dropped, and passages without a code stay only if they match something else the user
   described ("E61 **and water at the bottom**"). Then drop near-duplicates, pack into a 600-token budget, and
   label the passages `[S1]`… (4 tokens instead of `manual:bosch-shx9pcl5n:p28`, 12 tokens, every time a
   source is cited).

## Where the AI is

| Step | Model | Role |
|---|---|---|
| Photo (optional) | CLIP ViT-B/32 (local) | image → similar manual page: **retrieval**, not generation |
| Photo (optional) | vision LLM (Groq `qwen/qwen3.8-27b`) | reads error code / brand / model from the photo |
| Retrieval | bge-small (local), BM25 | embeddings and keyword weights: **retrieval** |
| Rerank / compress | ms-marco MiniLM cross-encoder (local) | relevance scores: **retrieval** |
| Generate | Groq `openai/gpt-oss-20b` (free tier), one call | writes the diagnosis and steps from `[S#]` sources |

The LLM does **not** choose what to search, judge relevance, extract the error code from text, rate its own
confidence or produce the safety advice. Those are all code. Confidence comes from rerank relevance, an exact
code match, brand match and **word support** (the share of a step's words found in the passages it cites).
Steps citing a source that wasn't given are removed.

## Results

From `scripts/eval_rag.py`, on 19 answerable questions (6 by error code, 13 in plain words) plus 4 out of
scope. Full table: [EVAL_RESULTS.md](EVAL_RESULTS.md).

| Configuration | Hit@1 | Hit@3 | MRR@10 |
|---|---|---|---|
| v1 (old index, keyword search only) | 79% | 89% | 0.84 |
| v2 BM25 only | 68% | 89% | 0.81 |
| v2 dense only | 53% | 79% | 0.68 |
| v2 hybrid (BM25 + dense, RRF) | 84% | 95% | 0.90 |
| v2 hybrid + error-code lane | 100% | 100% | 1.00 |
| v2 full (+ rerank fusion), what runs | 100% | 100% | 1.00 |

- **Tokens to the LLM:** median **283** context tokens vs. 1,194 for "top-5 whole chunks": **81% fewer**.
  A full request is **259 to 641 input tokens** (154 for the system prompt + 105 to 487 for question and
  sources), so dozens of questions fit in a free tier's per-minute limit.
- The compressed context still contains a correct page for **19/19** questions.
- **4/4** out-of-scope questions were stopped before the LLM (0 tokens).
- Neither keyword nor dense search wins alone; fused, they beat both. The error-code lane fixes the rest.

**Caveats (say these out loud):** 19 questions is small, and the thresholds (`MIN_RELEVANCE`, ordering) were
chosen on this same set, so these numbers are optimistic. One gold label (n13) was widened after inspecting a
miss, because other brands word "won't drain" differently. Next step: a held-out set of new questions written
by someone who hasn't seen the manuals, plus answer-level checks (are the steps correct?), not only retrieval.

## Later changes (after these measurements)

- **Category-aware relaxation.** A category the user picked is only widened to all appliances when it has
  *no* hits (before: fewer than 3). Small categories, e.g. one enrolled IKEA product, stay on topic.
- **Contextual sentence scoring.** Compression scores each sentence together with its manual and section
  name. Alone, “Wipe clean with a cloth” scored ~0 for “how do I clean my BILLY”, because the sentence does
  not mention BILLY. Re-running the evaluation after both changes: still 100% Hit@1, 19/19 context hits,
  ~79% fewer tokens.

## Known limits

- PDF table extraction is noisy for some manuals (scrambled cells); this limits plain-language questions.
- Letter-only error codes (LG `IE`, `OE`) aren't recognised; the code pattern needs a digit to avoid
  matching ordinary words.
- The cross-encoder is trained on web search, not appliance manuals: good as a gate, weak at ordering.
- Images are retrieved by CLIP at page level. ColPali (patch-level) would be better but needs a GPU.
