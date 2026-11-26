# What data HomeFix needs (and how to collect it)

HomeFix answers from two kinds of data. The assistant can only cite what is in here, so
**better data = better answers**.

| | What | Where it goes | Trust |
|---|---|---|---|
| 1 | **Official manuals** (PDF) | `data/manuals/` → `scripts/ingest_manual.py` | Authoritative |
| 2 | **Community fixes**: Reddit threads, iFixit answers, YouTube repair videos | `data/community/*.json` → `scripts/seed_sample.py` | Anecdotal, always labelled |

---

## Start small: pick a focus
Don't collect everything. Pick **3 appliances × 1 brand each**, and for each one the
**5–10 most common error codes**. Suggested set:

| Appliance | Brand / model | Example codes to search |
|---|---|---|
| Washer | Bosch Serie 4/6 (WAN28…, WAT28…) | E17, E18, E23, F21, F43 |
| Dishwasher | Bosch or Miele | E15, E24, E25, F11 (Miele) |
| Fridge | Samsung (RF…, RS…) | 22E, 33E, 5E, "not cooling" |

Target for the first version: **3 manuals, ~30 community items** (about 10 per appliance,
mixed Reddit / YouTube / iFixit). That's enough for the demo and the evaluation set.

---

## 1. Manuals (PDF)
**Where to find them:** the manufacturer's site (e.g. Bosch: *Service → Manuals*, search the
model number from the label inside the door), or ManualsLib.

Two ways to add one:
- **On the page:** pick the category → *+ Add a manual*, or *Others → Create a category*.
- **For the shared set:** add an entry (manual_id, brand, model, appliance_type, url) to
  `data/manuals_catalog.json` and run `python scripts/ingest_catalog.py <manual_id>`. It downloads the PDF,
  keeps only English pages, and indexes it. Teammates get the same manuals by running the script.
Prefer manuals that contain an **error code table** and a **troubleshooting** section:
that's what the assistant uses most.

Record for each: brand, exact model, appliance type, language, source URL.

---

## 2. Community fixes (Reddit / YouTube / iFixit)
Copy `data/community/_template.json` to e.g. `data/community/bosch-washer.json` and fill one
entry per thread or video:

| Field | Required | What to put |
|---|---|---|
| `post_id` | ✓ | Unique id: `r1, r2…` (Reddit), `y1…` (YouTube), `i1…` (iFixit) |
| `source` | ✓ | `reddit` · `youtube` · `ifixit` |
| `url` | ✓ | The link to the thread / video (this becomes the "Open on Reddit ↗" button) |
| `title` | ✓ | Thread or video title |
| `body` | ✓ | The problem, **summarised in your own words**, 1–3 sentences |
| `accepted_answer` | ✓ | What fixed it / what the video shows, 1–3 sentences |
| `brand`, `model` | | As exact as you know |
| `appliance_type` | ✓ | lowercase: `washer`, `dishwasher`, `fridge`, … (must match the manual's type) |
| `error_codes` | | e.g. `["E18"]` (exact spelling as on the display). Auto-detected from title/body if omitted |
| `resolved` | | `true` if the poster confirmed it worked |
| `score` | | Reddit upvotes on the answer (0 for videos) |

Then load it (safe to re-run):
```bash
python scripts/seed_sample.py
```

### Search queries that work
- Reddit: `site:reddit.com bosch washer E18` (Google), or search inside **r/appliancerepair**,
  **r/fixit**, **r/HomeImprovement**
- YouTube: `bosch washer E18 fix`, `bosch drain pump filter cleaning`
- iFixit: ifixit.com → search the model → *Answers* section

### What makes a good item
- ✅ The thread has a **confirmed fix** ("that worked, thanks!") or the video shows the whole repair
- ✅ Same brand + appliance type as one of your manuals
- ✅ Adds something the manual doesn't (e.g. "if E18 comes back, the impeller is cracked")
- ❌ Unanswered threads, pure speculation, "just call a technician" with no detail
- ❌ Anything about **gas, mains wiring or refrigerant**: HomeFix refers those to a professional anyway

---

## Rules (put these in your written reflection)
- **Summarise, don't copy.** Store a short summary + the link, not the full text of threads or video transcripts.
- **No personal data.** No usernames, names, faces, addresses.
- **Respect terms of use.** Collecting by hand for a course project is fine; automated scraping
  needs the official Reddit / YouTube APIs and their terms (ask your supervisor first).
- **Forum text is untrusted.** The assistant treats it as data, never as instructions (prompt injection).

---

## Checklist
- [ ] 3 manuals downloaded and ingested
- [ ] ~10 community items per appliance in `data/community/*.json`
- [ ] Every item has `url`, `title`, `appliance_type`, and a summary of the fix
- [ ] `python scripts/seed_sample.py` runs without errors
- [ ] Ask the page a question for each error code you collected
