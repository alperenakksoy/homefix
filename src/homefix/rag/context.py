"""Stage 4 - Context compression: send the LLM sentences, not chunks.

A troubleshooting chunk lists 6-10 error codes in ~200 tokens; the user asked
about ONE. Sending whole chunks wastes most of the budget on other codes, and
small models then mix them up. So, per relevant chunk (relevance >= MIN_RELEVANCE):

  a) the chunk matches the user's error code  -> keep the CODE WINDOW: from the
     code to the next different code ("E:21-30 lights up ... Rearrange the dishware.")
  b) otherwise -> split into sentences, score each sentence with the same
     cross-encoder, keep the best ones (+ the sentence after the best one, which
     is usually the fix), in their original order. If (a) found the user's code,
     these passages must earn their place: see _belongs().

Then: drop near-duplicate passages (word-overlap Jaccard >= 0.75), and pack
greedily by rerank score into a TOKEN BUDGET (default 600; community posts may
use at most 25%). Each passage gets a short id [S1], [S2] ... : 4 tokens instead
of "manual:bosch-shx9pcl5n:p28" (12 tokens) every time the LLM cites it.
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional

from homefix import damage as dmg
from homefix.ingestion.chunker import ERROR_CODE_RE, find_error_codes, split_sentences
from homefix.rag.query import STOPWORDS, Query
from homefix.rag.rerank import MIN_RELEVANCE, relevance_scores, rerank_query_text, doc_text
from homefix.tokens import count_tokens

MAX_PASSAGE_TOKENS = 110
MAX_SOURCES = 6
FORUM_SHARE = 0.25
DUPLICATE_JACCARD = 0.75
RELATIVE_FLOOR = 0.3          # drop chunks scoring < 30% of the best one
FORUM_MIN_RELEVANCE = 0.3     # community posts need a clearer match than manual text
NAIVE_TOP_K = 5               # the baseline we compare against: "top-5 chunks, sent whole"


def _code_pattern(code: str) -> re.Pattern:
    parts = re.findall(r"[A-Z]+|\d+", code.upper())
    return re.compile(r"(?<![A-Z0-9])" + r"\s?[:\-]?\s?".join(map(re.escape, parts)) + r"(?![0-9])", re.I)


def code_window(text: str, codes: List[str], max_tokens: int = MAX_PASSAGE_TOKENS + 30) -> Optional[str]:
    """Text from the user's error code up to the next DIFFERENT error code."""
    best = None
    for code in codes:
        for m in _code_pattern(code).finditer(text):
            end = len(text)
            for nxt in ERROR_CODE_RE.finditer(text, m.end()):
                if re.sub(r"[\s:\-]", "", nxt.group(0)).upper() != code and nxt.start() > m.end() + 15:
                    end = nxt.start()
                    break
            win = text[m.start():end].strip()
            if best is None or len(win) > len(best):   # the full entry, not an index mention
                best = win
    if not best:
        return None
    return _trim_to_tokens(best, max_tokens)


def _trim_to_tokens(text: str, max_tokens: int) -> str:
    if count_tokens(text) <= max_tokens:
        return text
    out = []
    for s in split_sentences(text):
        if count_tokens(" ".join(out + [s])) > max_tokens:
            break
        out.append(s)
    if out:
        return " ".join(out)
    words = text.split()                     # one huge sentence: cut by words
    while words and count_tokens(" ".join(words)) > max_tokens:
        words = words[: int(len(words) * 0.85)]
    return " ".join(words) + " …"


def _words(t: str) -> set:
    return set(re.findall(r"[a-z0-9]+", t.lower()))


def _jaccard(a: str, b: str) -> float:
    wa, wb = _words(a), _words(b)
    return len(wa & wb) / max(1, len(wa | wb))


def _section(c: dict) -> str:
    sp = c.get("section_path") or []
    last = (sp[-1] if isinstance(sp, list) and sp else str(sp or ""))
    last = last.split("\n")[-1]
    return re.sub(r"^[\d\s\u2000-\u200b]+", "", last).strip()[:50]


def _label(c: dict) -> str:
    if c.get("source") == "forum":
        return f"Community post ({c.get('site') or 'forum'}{', solved' if c.get('resolved') else ''})"
    name = " ".join(filter(None, [c.get("brand"), c.get("model")])) or c.get("manual_id")
    sec = _section(c)
    return f"{name} manual p.{c.get('page_no')}" + (f", {sec}" if sec else "")


def _select_sentences(q_text: str, cands: List[dict], method: str) -> Dict[int, str]:
    """Best sentences per chunk, scored in ONE batched cross-encoder call."""
    jobs = []                                # (cand index, sentence index, sentence)
    sents_of: Dict[int, List[str]] = {}
    for i, c in enumerate(cands):
        sents = split_sentences(c.get("text") or "")
        sents_of[i] = sents
        jobs += [(i, j, s) for j, s in enumerate(sents)]
    # Score each sentence WITH its context (manual + section). Alone, "Wipe clean with a cloth" scores ~0
    # for "how do I clean my BILLY": the cross-encoder can't see the sentence is about BILLY.
    ctx = {i: f"{' '.join(filter(None, [c.get('brand'), c.get('model')]))} · {_section(c)}: " for i, c in enumerate(cands)}
    scores = relevance_scores(q_text, [ctx[i] + s for i, _, s in jobs], method) if jobs else []
    by_cand: Dict[int, List[tuple]] = {}
    for (i, j, s), sc in zip(jobs, scores):
        by_cand.setdefault(i, []).append((j, sc))
    out = {}
    for i, scored in by_cand.items():
        sents = sents_of[i]
        best_j, best = max(scored, key=lambda x: x[1])
        keep = {j for j, sc in sorted(scored, key=lambda x: -x[1])[:3] if sc >= 0.5 * best}
        keep.add(best_j)
        if best_j + 1 < len(sents):          # the sentence after the problem is usually the fix
            keep.add(best_j + 1)
        if cands[i].get("kind") == "table" and sents:
            keep.add(0)                      # table header row
        picked = [sents[j] for j in sorted(keep)]
        while len(picked) > 1 and count_tokens(" ".join(picked)) > MAX_PASSAGE_TOKENS:
            worst = min((j for j in sorted(keep) if j != best_j), key=lambda j: dict(scored).get(j, 0))
            keep.discard(worst)
            picked = [sents[j] for j in sorted(keep)]
        out[i] = _trim_to_tokens(" ".join(picked), MAX_PASSAGE_TOKENS)
    return out


# Words about the code itself ("what does it mean, how do I fix it", "keeps flashing"): they name no symptom.
CODE_TALK = {"mean", "fix", "solve", "repair", "say", "giv", "appear", "read", "see", "flash", "blink", "light", "lit",
             "alternately", "alternate"}


def _stems(text: str) -> set:
    return {re.sub(r"(ing|es|ed|e|s)$", "", w) for w in re.findall(r"[a-z]{3,}", text.lower()) if w not in STOPWORDS}


def _symptoms(q: Query) -> set:
    """What the user described besides the code: "E61 and water at the bottom" -> water, bottom. A bare code -> nothing."""
    return _stems(q.search_text) - _stems(" ".join(q.error_codes)) - {w for t in CODE_TALK for w in _stems(t)}


def _belongs(q: Query, chunk: dict, passage: str) -> bool:
    """We already have the manual's entry for the user's code. Is this other passage still evidence?
      its chunk names other codes only   no: another problem. Look at the CHUNK, because sentence selection can cut the
                                         code off ("A different error code appears ... E:01-00 to E:90-10 ... pull the plug")
      no code at all                     only when it is about something else the user described; else it is a page that
                                         just sounds like "error" or "Bosch" (seen for E21: the warranty)."""
    codes = set(chunk.get("error_codes") or []) | set(find_error_codes(chunk.get("text") or ""))
    if codes:
        return bool(codes & set(q.error_codes))
    return bool(_symptoms(q) & _stems(passage))


def _forum_ok(q: Query, c: dict) -> bool:
    """Community posts are anecdotes: stricter bar than manuals. Same appliance, no
    conflicting error code, and clearly relevant."""
    if c.get("relevance", 0) < FORUM_MIN_RELEVANCE and not c.get("exact_code"):
        return False
    app = str(c.get("appliance_type") or "").lower()
    if q.appliance_type and app and app != q.appliance_type.lower():
        return False
    codes = set(c.get("error_codes") or [])
    return not (q.error_codes and codes and not codes & set(q.error_codes))


def _forum_passage(c: dict) -> str:
    text = " - ".join(filter(None, [c.get("title"), c.get("accepted_answer") or c.get("body")]))
    return _trim_to_tokens(text, 70)


def build_context(q: Query, manual: List[dict], forum: List[dict], budget: int = 600,
                  method: str = "cross-encoder", visual: Optional[dict] = None) -> dict:
    q_text = rerank_query_text(q)
    best = max([c.get("relevance", 0) for c in manual] or [0])
    floor = max(MIN_RELEVANCE, RELATIVE_FLOOR * best)       # absolute AND relative cut-off
    rel_manual = [c for c in manual if c.get("relevance", 0) >= floor or c.get("exact_code")][:MAX_SOURCES + 2]
    rel_forum = [c for c in forum if _forum_ok(q, c)][:3]

    # a) code windows  b) best sentences
    passages = []
    need_sentences = []
    for c in rel_manual:
        win = code_window(c.get("text") or "", q.error_codes) if q.error_codes and c.get("exact_code") else None
        if win:
            passages.append({**c, "passage": win, "how": "code window"})
        else:
            need_sentences.append(c)
    picked = _select_sentences(q_text, need_sentences, method)
    code_found = bool(passages)
    for i, c in enumerate(need_sentences):
        text = picked.get(i)
        if not text:
            continue
        if code_found and not _belongs(q, c, text):
            continue
        passages.append({**c, "passage": text, "how": "best sentences"})
    passages.sort(key=lambda p: -p.get("score", 0))
    forum_passages = [{**c, "passage": _forum_passage(c), "how": "title + answer"} for c in rel_forum]

    # The page the vision model read for the photo is evidence too.
    if visual and visual.get("notes"):
        passages.insert(0, {"source": "manual", "cite": f"manual:{visual['manual_id']}:p{visual['page_no']}",
                            "manual_id": visual["manual_id"], "page_no": visual["page_no"], "brand": visual.get("brand"),
                            "model": visual.get("model"), "section_path": ["Page matching your photo"],
                            "passage": visual["notes"], "how": "vision model read the matched page",
                            "relevance": 0.5, "score": 0.5, "matched_by": "image"})

    # Drop near-duplicates (sibling manuals with slightly different wording)
    unique: List[dict] = []
    for p in passages + forum_passages:
        dup = next((u for u in unique if _jaccard(u["passage"], p["passage"]) >= DUPLICATE_JACCARD), None)
        if dup:
            dup.setdefault("also_in", []).append(p["cite"])
        else:
            unique.append(p)

    # Pack into the budget: manual first, community capped at FORUM_SHARE
    forum_cap = int(budget * FORUM_SHARE)
    used, forum_used, sources = 0, 0, []
    for p in unique:
        line = f"[S0] {_label(p)}: {p['passage']}"
        cost = count_tokens(line)
        is_forum = p.get("source") == "forum"
        if len(sources) >= MAX_SOURCES or used + cost > budget or (is_forum and forum_used + cost > forum_cap):
            continue
        used += cost
        forum_used += cost if is_forum else 0
        sources.append({**p, "sid": f"S{len(sources) + 1}", "tokens": cost})

    lines = [f"[{s['sid']}] {_label(s)}: {s['passage']}" for s in sources]
    context = "\n".join(lines)

    facts = [f"error code {', '.join(q.error_codes)}" + (" (read from the photo)" if q.origin.get("error_code") == "photo" else "")
             if q.error_codes else None,
             q.brand and f"brand {q.brand}", q.model and f"model {q.model}", q.appliance_type and f"appliance {q.appliance_type}",
             q.message and f'the display shows "{q.message}"', q.damage and "visible damage: " + "; ".join(dmg.words(d) for d in q.damage)]
    prompt = "\n".join(filter(None, [
        f"Question: {q.question}",
        "Known: " + " · ".join(filter(None, facts)) if any(facts) else None,
        f"Photo: {q.photo_note}" if q.photo_note else None,
        f"Already tried (do not repeat, give the next likely cause): {q.follow_up}" if q.follow_up else None,
        "",
        "Sources:",
        context or "(none)",
    ]))

    naive = sorted(manual, key=lambda c: -c.get("score", 0))[:NAIVE_TOP_K] + forum[:3]
    naive_tokens = sum(count_tokens(doc_text(c, 10_000)) for c in naive)
    has_manual = any(s.get("source") == "manual" for s in sources)
    return {
        "sources": [{k: s.get(k) for k in ("sid", "cite", "source", "manual_id", "page_no", "brand", "model",
                                         "section_path", "kind", "passage", "how", "relevance", "score", "tokens",
                                         "also_in", "exact_code", "matched_by", "post_id", "site", "url", "title",
                                         "body", "accepted_answer", "resolved", "votes")} for s in sources],
        "context": context,
        "prompt": prompt,
        "tokens": {"context": used, "prompt": count_tokens(prompt), "naive_top5_chunks": naive_tokens,
                   "retrieved": sum(count_tokens(doc_text(c, 10_000)) for c in manual + forum),
                   "saved_pct": round(100 * (1 - used / naive_tokens)) if naive_tokens else 0},
        "enough_evidence": bool(sources) and (has_manual or any(s.get("relevance", 0) >= 0.3 for s in sources)),
        "has_manual": has_manual,
    }
