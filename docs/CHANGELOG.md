# Changelog

## 1.1.0 (unreleased): photo robustness
Tested the Diagnose photo path end to end for the first time since the switch to Groq's vision model, with
phone-like photos (angle, glare, blur, noise, dark, sideways). Found and fixed:
- **Silent failures.** Each photo sent ~4,300 image tokens (photo + a manual page) against a 7,000/minute free
  limit, so a 2nd photo within a minute failed and the user just got a vague answer. Now the manual page goes
  along only when CLIP says the photo really shows it (≥ 0.75: ~1,900 tokens per photo), and when the limit is hit
  the workflow waits the seconds Groq names and retries once (Groq offers only one vision model, so no backup).
  If it still fails, the answer says so: "wait 30 s or type the code".
- **Photo quality check** (image statistics, no model): small, dark (judged on the highlights, so a lit display
  in a dark room passes), washed out, blurry (denoised edge strength). Shown as advice on the answer and in the trace.
- **Upright photos**: EXIF rotation applied in the API and in the browser. Dark photos are contrast-lifted
  before the vision model sees them.
- **Misread codes corrected** against the codes in that appliance's manuals ("E3O" → E30, "F21" → E21): one
  closest code or none, never a guess between two. The answer tells the user what was read and what was used.
- HEIC photos in browsers that can't open them: a clear message instead of a failure.
- **Confirm the photo first.** With a photo, the page reads it (CLIP + vision, code checked against the manuals) and asks
  "Is this what your display shows?" with the code and brand editable. The confirmed read is sent instead of the photo, so
  there is no second vision call. New: `POST /rag/photo_check`, n8n branch *Only reading the photo?*.
- **Answer cache.** After stage 4 the key is appliance + brand + codes (or keywords) + follow-up + the exact passages; a hit
  skips the LLM (n8n *Answer cached?*), and stage 6 still grounds the reused text. Hits on the same question, the same clicked
  suggestion or the same confirmed photo; different wording usually selects different sentences and is answered fresh.
  SQLite table `answer_cache`, 14 days, at most 2,000 answers. The live page shows "no language-model call".
- **RAGAS evaluation of the answers** (`scripts/eval_ragas.py`): context precision, context recall, faithfulness and answer
  relevancy for every question, asked through the real workflow and judged by a larger model than the one that answers. Also
  counts steps taken from the entry of another problem, which none of the four metrics shows. Waits for Groq's per-minute
  limits, stops at the daily one and continues later without repeating calls. Reference answers: `data/eval/references.json`.
- **Irrelevant sources for error codes** (seen for an E21 photo: a power-cycle step from another problem, and a warranty page).
  Two causes. (1) The filter for other codes read only the selected sentences, not the chunk: the entry "A different error code
  appears ... E:01-00 to E:90-10" lost its codes and passed, and so did any passage without a code (warranty, page footers,
  a web address). Now the chunk is checked, and a passage without a code needs a symptom the user described. (2) The 4 pages
  nearest to the photo (CLIP) were always listed as sources, also at 0.55-0.63, where they are unrelated. Now from 0.75.
- **Photos from the phone's library**: every photo field offers "Take photo" and "Choose photo" (before, phones could only open the camera).
- **Visible damage on photos.** The same vision call now lists physical damage (type, part, how sure). Rules in `damage.py`, not
  the model, decide what is dangerous: burnt or damaged electrics and cracked glass get fixed safety advice, no steps and no
  answer LLM call. Other damage (torn seal, blockage, limescale...) becomes part of the search. The user can untick wrong items.
  Checked on 7 freely licensed photos: 2/2 dangerous ones flagged, no damage invented on 4 without any, 1 faint LCD crack missed.
- **Text messages on the display.** Without an error code, the words shown ("PRESS START", "Wasserfilter wechseln") are read,
  translated to English and looked up in the manuals; matching sentences are offered to pick from. A match must contain the
  message's own words, tolerating misread letters (`rag/display_text.py`).
- **With and without RAG** (`/architecture#compare`): the same question to the same model, from memory and with retrieval,
  side by side. New n8n workflow 06 (no retrieval; same model, temperature, format, and the same option to say "not found").
  Every step on both sides gets the same word-support measure (`POST /rag/compare_check`). Gas questions are not sent.
- **Break the RAG** (`/architecture#playground`): switch off keywords, meaning, exact code, reranker or compression and compare
  with the full pipeline. Runs the production functions, no LLM call. Correct pages come from the evaluation's own rule, now
  shared in `rag/gold.py`. Measured: "E:21-30" without the code lane drops from rank 1 to 8; without the reranker an
  out-of-scope question reaches the LLM; without compression one question sends 3,037 instead of 340 tokens.
- **Guided repair**: one step at a time, full screen, with the manual page and "Did that fix it?". When all steps fail it asks for
  the next cause, sending every step already tried (follow-up text limit 300 -> 700 characters). Repeated steps are dropped, and
  with an error code a new cause must cite a passage that mentions the code (the model had offered rinse aid for E21).
- Guide (PDF, 44 pages): photo safeguards, the confirm step and the answer cache, the new workflow diagram, photo results.
- `scripts/eval_photos.py`: real photos through the real workflow, scored on code, brand and manual
  (`data/eval/photos/labels.json`; your own photos stay out of git). `docs/EVAL_PHOTOS.md`.
- `./homefix.sh workflows`: loads the workflow files into the running n8n correctly (an import without the
  workflow id creates an inactive copy, and n8n 2.x runs the published version, not the draft).

## 1.0.0 — 2026-12-14
First complete release (branch `feature/multimodal-agent`).

**RAG pipeline**
- Six stages with one LLM call: query understanding (rules), hybrid retrieval (BM25 + bge-small + exact
  error-code lane, RRF), cross-encoder rerank (rank fusion, relevance gate), context compression (code window /
  contextual best sentences, 600-token budget), Groq generation, grounding (citations, word support, confidence).
- Fix: a question that is only an error code ("E:21-30") found nothing: the code lane ranked its matches by
  keywords, and "E21" shares no keyword with a manual printing "E:21-30". It now ranks by meaning, and the
  keyword query also carries the split spelling ("E 21"). Two code-only questions added to the evaluation.
- Evaluation: 21 answerable + 4 out-of-scope questions; 100% Hit@1, 21/21 context hits, ~80% fewer tokens.

**Features**
- Diagnose with live suggestions and coverage warnings; History; My appliances; personal key (same data on any device).
- Assembly: IKEA instructions by article number, product link, instruction PDF links or label photo; Assemble /
  Take apart; "Where am I?" photo matching; My furniture; product facts and care documents answerable in the chat.
  Viewer shown as soon as pages are rendered (FAXÄLVEN: 6 s instead of 42 s), indexing continues in the background.
- Live architecture page (/architecture), several users at once.

**Mobile**
- Tab bar, bottom-sheet key menu, 16 px inputs (no iOS zoom), ~40 px tap targets, safe areas, home-screen icon
  and manifest, small JPEG thumbnails in the viewer (~15x less data).

**Operations**
- `./homefix.sh` start / status / share / restart / stop / logs.
- Pinned Docker images (Qdrant v1.20.2, n8n 2.48.6), `requirements.lock`, version 1.0.0 in `/health`.
- Limits for shared links: PDFs ≤ 50 MB; per visitor 5 uploads and 10 new IKEA fetches per 10 minutes.

**Docs**
- `docs/HomeFix_Guide.pdf` (build, run, share, teach) and its generator in `docs/guide/`.
