"""Measure the ANSWERS with RAGAS (scripts/eval_rag.py measures only the retrieval).

    python scripts/eval_ragas.py --plan               # what would run, what it costs; no calls
    python scripts/eval_ragas.py --only c1            # one question: a cheap first test
    python scripts/eval_ragas.py                      # everything; run it again to continue after a daily limit
    python scripts/eval_ragas.py --run after_fix      # a second run, kept next to the first ("baseline")

Setup, in its OWN environment so the app's .venv stays as it is:
    python3.12 -m venv .venv-eval && .venv-eval/bin/pip install -r requirements-eval.txt
    export GROQ_API_KEY=...          (or put GROQ_API_KEY=... in .env, which git ignores)

What happens
  1. ASK    every question of data/eval/queries.json goes through the real workflow (n8n webhook), once.
            The answers are saved, so judging can stop and continue without asking again (--fresh asks again).
  2. JUDGE  a second, larger model scores each answer with the RAGAS metrics:
              context precision   are the useful passages ranked above the useless ones?   needs a reference answer
              context recall      is everything in the reference found in the passages?    needs a reference answer
              faithfulness        is every claim of the answer supported by the passages?
              answer relevancy    does the answer address the question?
            From the same verdicts, without extra calls: "wrong-problem steps", steps that cite only passages the
            judge found useless. None of the four metrics shows those (see "Limits" in the report).
            Out-of-scope questions are not judged: the right answer is "not found", which code can check.
  3. REPORT docs/EVAL_RAGAS.md

Reference answers: data/eval/references.json. Only entries with "approved": true are used for the two metrics
that need them; --include-drafts also uses the others and says so in the report.

Groq's free tier limits requests and tokens per minute AND per day, per model. The judge therefore waits between
calls, follows the wait time Groq sends back, stores every verdict (data/eval/ragas/judge_cache.jsonl), and stops
cleanly at the daily limit. Verdicts already stored cost nothing the next time.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import mimetypes
import os
import re
import sys
import time
from collections import deque
from pathlib import Path

os.environ.setdefault("RAGAS_DO_NOT_TRACK", "true")     # no usage statistics to the RAGAS authors

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

WEBHOOK = "http://localhost:5678/webhook/diagnose"
JUDGE_URL = "https://api.groq.com/openai/v1"
JUDGE_MODEL = "openai/gpt-oss-120b"      # same maker as the answer model, 6x larger; see "Limits" in the report
OUT = ROOT / "data" / "eval" / "ragas"   # answers, verdicts: contain manual text, so not in git
METRICS = ["context_precision", "context_recall", "faithfulness", "answer_relevancy"]
NEED_REFERENCE = {"context_precision", "context_recall"}
MAX_OUTPUT = 2048                        # judge: its reasoning + the JSON
ASK_PACE_S = 8                           # answer model: ~7 questions a minute stays under its per-minute limits


class DailyLimit(Exception):
    """The judge's quota for today is used up."""


# --------------------------------------------------------------------------- #
# Questions and references
# --------------------------------------------------------------------------- #
def load_questions(only: str = "") -> list:
    """queries.json + our reference answers. Photo cases live in references.json: eval_rag.py can't use them."""
    refs = json.loads((ROOT / "data/eval/references.json").read_text())
    qs = json.loads((ROOT / "data/eval/queries.json").read_text())["queries"] + refs.get("photo_cases", [])
    out = []
    for q in qs:
        r = refs["references"].get(q["id"], {})
        out.append({**q, "reference": r.get("reference") or None, "approved": r.get("approved") is True,
                    # what the judge reads as "the question": "E10" alone hides that it is about a washer
                    "asked": r.get("judge_question") or q["text"]})
    wanted = {x.strip() for x in only.split(",") if x.strip()}
    unknown = wanted - {q["id"] for q in out}
    if unknown:
        sys.exit(f"Unknown question id: {', '.join(sorted(unknown))}")
    return [q for q in out if not wanted or q["id"] in wanted]


def answer_model() -> str:
    """The model that writes the answers, from the workflow file."""
    wf = json.loads((ROOT / "n8n/workflows/04-diagnose-rag.json").read_text())
    return next(n["parameters"]["model"] for n in wf["nodes"] if n["type"].endswith("lmChatGroq"))


# --------------------------------------------------------------------------- #
# 1. Ask the app
# --------------------------------------------------------------------------- #
def to_sample(res: dict) -> dict:
    """The webhook's JSON -> what RAGAS needs. Only what the LLM wrote, only passages the LLM was sent."""
    # Added by code after the LLM (rag/answer.py), so not a claim of the LLM:
    diagnosis = re.sub(r"\s*\(No .{1,40} manual is available; these steps come from a similar model's manual\.\)$", "",
                       res.get("diagnosis") or "")
    diagnosis = re.sub(r"^I read \S+ on your display\. ", "", diagnosis)
    steps = res.get("steps") or []
    contexts, ids, image_only = [], [], []
    for e in res.get("manual_evidence") or []:
        if not e.get("text"):                  # a page CLIP found similar to the photo: listed, never sent as text
            image_only.append(e["id"])
            continue
        contexts.append(f"{e['manual_name']} manual p.{e['page']}, {e['section']}: {e['text']}")
        ids.append(e["id"])
    for e in res.get("forum_evidence") or []:
        contexts.append(f"Community post: {e.get('title')} - {e.get('excerpt')}")
        ids.append(e["id"])
    cited = {c for s in steps for c in s.get("citations") or []}
    return {"answer": "\n".join([diagnosis] + [f"{i}. {s['text']}" for i, s in enumerate(steps, 1)]),
            "n_steps": len(steps), "steps": [{"text": s["text"], "citations": s.get("citations") or []} for s in steps],
            "contexts": contexts, "context_ids": ids, "image_only": image_only,
            "not_cited": [i for i in ids + image_only if i not in cited],
            "mode": res.get("answer_mode"), "cached": bool(res.get("cached"))}


def ask(q: dict) -> dict:
    form = {"text": (None, q["text"]), "appliance_type": (None, q.get("category") or "")}
    if q.get("photo"):
        photo = ROOT / "data/eval/photos" / q["photo"]
        form["image"] = (photo.name, photo.read_bytes(), mimetypes.guess_type(photo.name)[0] or "image/jpeg")
    r = httpx.post(WEBHOOK, files=form, timeout=180)
    r.raise_for_status()
    if not r.content:
        raise RuntimeError("empty reply from n8n: open the last execution of workflow 04")
    return to_sample(r.json())


def collect(questions: list, path: Path, fresh: bool) -> dict:
    answers = json.loads(path.read_text()) if path.exists() else {}
    # "extractive" = the answer model failed (usually its rate limit), so the app copied manual sentences.
    # That is not the system we want to measure: ask those again.
    todo = [q for q in questions if fresh or q["id"] not in answers or answers[q["id"]]["mode"] == "extractive"]
    print(f"1. Ask: {len(questions) - len(todo)} answers already saved, {len(todo)} to ask")
    for i, q in enumerate(todo):
        if i:
            time.sleep(ASK_PACE_S)
        try:
            a = ask(q)
        except httpx.ConnectError:
            sys.exit("n8n does not answer on port 5678. Start the app first: ./homefix.sh start")
        except Exception as e:                 # one failed question must not lose the others
            print(f"   {q['id']:4} ERROR {str(e)[:140]}")
            continue
        answers[q["id"]] = {**a, "question": q["text"], "asked_at": time.strftime("%Y-%m-%d %H:%M")}
        path.write_text(json.dumps(answers, indent=1, ensure_ascii=False))
        print(f"   {q['id']:4} {a['mode']:12} {a['n_steps']} steps, {len(a['contexts'])} passages"
              + (" (from the app's answer cache)" if a["cached"] else ""), flush=True)
    return answers


# --------------------------------------------------------------------------- #
# 2. The judge
# --------------------------------------------------------------------------- #
class Pacer:
    """Stay under requests and tokens per minute: remember the last 60 seconds."""

    def __init__(self, rpm: int, tpm: int, clock=time.monotonic, sleep=time.sleep):
        self.rpm, self.tpm, self.clock, self.sleep = rpm, tpm, clock, sleep
        self.calls: deque = deque()            # [time, tokens]

    def wait(self, tokens: int) -> None:
        while True:
            now = self.clock()
            while self.calls and now - self.calls[0][0] >= 60:
                self.calls.popleft()
            used = sum(t for _, t in self.calls)
            if not self.calls or (len(self.calls) < self.rpm and used + tokens <= self.tpm):
                self.calls.append([now, tokens])
                return
            self.sleep(max(0.5, 60 - (now - self.calls[0][0])))

    def correct(self, tokens: int) -> None:    # the real count, once the reply is here
        if self.calls:
            self.calls[-1][1] = tokens


def make_judge(key: str, model: str, url: str, rpm: int, transport=None, sleep=time.sleep):
    """A RAGAS LLM that talks to any OpenAI-compatible API, slowly, and never pays twice for the same verdict."""
    from pydantic import ValidationError
    from ragas.llms.base import InstructorBaseRagasLLM

    class Judge(InstructorBaseRagasLLM):
        def __init__(self):
            self.http = httpx.Client(base_url=url, headers={"Authorization": f"Bearer {key}"}, timeout=120,
                                     transport=transport)
            self.pacer = Pacer(rpm, 7500, sleep=sleep)          # corrected by the reply's headers
            self.cache_file = OUT / "judge_cache.jsonl"
            self.cache = {}
            if self.cache_file.exists():
                for line in self.cache_file.read_text().splitlines():
                    try:
                        row = json.loads(line)
                    except ValueError:         # half a line: the script was stopped while writing
                        continue
                    self.cache[row["key"]] = row["out"]
            self.calls = self.tokens = 0
            self.log = []                      # verdicts of the current metric, for the report

        def _post(self, prompt: str, temperature: float) -> str:
            body = {"model": model, "temperature": temperature, "max_tokens": MAX_OUTPUT,
                    "response_format": {"type": "json_object"}, "messages": [{"role": "user", "content": prompt}]}
            for attempt in range(6):
                self.pacer.wait(len(prompt) // 4 + 600)
                try:
                    r = self.http.post("/chat/completions", json=body)
                except httpx.TransportError:   # Wi-Fi hiccup
                    sleep(5 * (attempt + 1))
                    continue
                if r.status_code == 429:
                    wait, msg = float(r.headers.get("retry-after") or 20), r.text
                    if re.search(r"per day|\bTPD\b|\bRPD\b", msg) or wait > 300:
                        raise DailyLimit(f"wait about {math.ceil(wait / 60)} min")
                    sleep(wait + 1)
                    continue
                if r.status_code >= 500:
                    sleep(5 * (attempt + 1))
                    continue
                if r.status_code in (401, 403, 404):
                    sys.exit(f"The judge API refused the request ({r.status_code}): {r.text[:200]}\n"
                             f"Check GROQ_API_KEY and that '{model}' is still offered (console.groq.com/docs/models).")
                if r.status_code == 400 and "json_validate_failed" in r.text:
                    return ""                  # the model broke the JSON: agenerate asks again
                if r.status_code >= 400:
                    raise RuntimeError(f"judge API {r.status_code}: {r.text[:200]}")
                if r.headers.get("x-ratelimit-limit-tokens", "").isdigit():
                    self.pacer.tpm = int(int(r.headers["x-ratelimit-limit-tokens"]) * 0.95)
                d = r.json()
                used = (d.get("usage") or {}).get("total_tokens") or 0
                self.pacer.correct(used)
                self.calls, self.tokens = self.calls + 1, self.tokens + used
                return d["choices"][0]["message"].get("content") or ""
            raise RuntimeError("the judge did not answer after 6 tries")

        def generate(self, prompt, response_model):
            k = hashlib.sha256(f"{model}\n{response_model.__name__}\n{prompt}".encode()).hexdigest()
            if k in self.cache:
                out = response_model.model_validate(self.cache[k])
            else:
                for temperature in (0, 0.2, 0.4):
                    text = self._post(prompt, temperature)
                    try:
                        out = response_model.model_validate_json(text[text.find("{"):text.rfind("}") + 1])
                        break
                    except ValidationError:
                        continue
                else:
                    raise RuntimeError("the judge's reply was not valid JSON, 3 times")
                self.cache[k] = out.model_dump()
                with self.cache_file.open("a") as f:
                    f.write(json.dumps({"key": k, "out": self.cache[k]}, ensure_ascii=False) + "\n")
            self.log.append(out)
            return out

        async def agenerate(self, prompt, response_model):
            return self.generate(prompt, response_model)

    return Judge()


def make_metrics(judge, embed=None) -> dict:
    """The four RAGAS metrics. Embeddings (answer relevancy) are local bge-small: free, and RAGAS's own default."""
    from ragas.embeddings.base import BaseRagasEmbedding
    from ragas.metrics.collections import AnswerRelevancy, ContextPrecision, ContextRecall, Faithfulness

    if embed is None:
        from homefix.ingestion.embedders import build_text_embedder
        model = build_text_embedder("bge-small", 384)
        embed = lambda text: model.embed([text])[0]             # noqa: E731

    class Local(BaseRagasEmbedding):
        def embed_text(self, text, **kw):
            return embed(text)

        async def aembed_text(self, text, **kw):
            return embed(text)

    # strictness = how many questions are generated from the answer. RAGAS repeats the same prompt 3 times;
    # at temperature 0 that returns (nearly) the same question 3 times, so once is enough.
    return {"context_precision": ContextPrecision(llm=judge), "context_recall": ContextRecall(llm=judge),
            "faithfulness": Faithfulness(llm=judge),
            "answer_relevancy": AnswerRelevancy(llm=judge, embeddings=Local(), strictness=1)}


def judge_one(q: dict, a: dict, metrics: dict, judge, use_ref: bool) -> dict:
    """Scores (None = not measurable) and, for low ones, what exactly the judge objected to."""
    scores, why, useless, off_topic = dict.fromkeys(METRICS), [], None, None
    if use_ref and not a["contexts"]:
        scores["context_precision"] = scores["context_recall"] = 0.0        # nothing found although it is answerable
    if not a["n_steps"]:
        scores["answer_relevancy"] = 0.0       # "I could not find this": RAGAS also gives 0 to a non-answer
    inputs = {"context_precision": {"user_input": q["asked"], "reference": q["reference"], "retrieved_contexts": a["contexts"]},
              "context_recall": {"user_input": q["asked"], "reference": q["reference"], "retrieved_contexts": a["contexts"]},
              "faithfulness": {"user_input": q["asked"], "response": a["answer"], "retrieved_contexts": a["contexts"]},
              "answer_relevancy": {"user_input": q["asked"], "response": a["answer"]}}
    for name in METRICS:
        if scores[name] is not None or (name in NEED_REFERENCE and not use_ref) or not a["contexts"] \
                or (name == "faithfulness" and not a["n_steps"]):
            continue
        judge.log.clear()
        value = float(metrics[name].score(**inputs[name]).value)
        scores[name] = None if math.isnan(value) else round(value, 3)
        if name == "context_precision":
            useless = {cid: v.reason for cid, v in zip(a["context_ids"], judge.log) if not v.verdict}
            off_topic = [s["text"] for s in a["steps"] if s["citations"] and set(s["citations"]) <= set(useless)]
            why += [f"passage not useful: `{cid}` ({reason})" for cid, reason in useless.items()]
            why += [f"wrong-problem step: \"{t}\" (cites only passages that are not useful)" for t in off_topic]
        elif name == "context_recall":
            why += [f"not in the passages: \"{c.statement}\"" for c in judge.log[-1].classifications if not c.attributed]
        elif name == "faithfulness" and hasattr(judge.log[-1], "statements"):
            why += [f"claim not supported: \"{s.statement}\" ({s.reason})" for s in judge.log[-1].statements
                    if not getattr(s, "verdict", 1)]
    return {"scores": scores, "why": why, "useful": None if useless is None else len(a["contexts"]) - len(useless),
            "off_topic": None if off_topic is None else len(off_topic)}


# --------------------------------------------------------------------------- #
# 3. Report
# --------------------------------------------------------------------------- #
def mean(rows: list, name: str) -> str:
    v = [r["scores"][name] for r in rows if r["scores"][name] is not None]
    return f"{sum(v) / len(v):.2f} (n={len(v)})" if v else "–"


def report(run: str, questions: list, answers: dict, results: dict, model: str, drafts: bool) -> str:
    cell = lambda v: "–" if v is None else f"{v:.2f}"            # noqa: E731
    head = [m.replace("_", " ").capitalize() for m in METRICS]
    normal = [q for q in questions if not q.get("negative") and not q.get("photo")]
    photo = [q for q in questions if q.get("photo")]
    neg = [q for q in questions if q.get("negative") and q["id"] in answers]
    done = [q for q in normal if q["id"] in results]
    extractive = [q["id"] for q in questions if answers.get(q["id"], {}).get("mode") == "extractive"]
    used_drafts = [q["id"] for q in done if drafts and q["reference"] and not q["approved"]]
    rows = [results[q["id"]] for q in done]
    L = [f"# Answer evaluation with RAGAS: run `{run}` (generated by `scripts/eval_ragas.py`)", "",
         f"_{time.strftime('%Y-%m-%d %H:%M')} · answers: `{answer_model()}` through n8n workflow 04 · judge: `{model}`_", ""]
    if len(done) < len(normal):
        L += [f"**Incomplete: {len(done)} of {len(normal)} questions judged.** Run the script again to continue.", ""]
    if used_drafts:
        L += [f"**Uses {len(used_drafts)} reference answers that are not approved yet: do not quote these numbers.**", ""]
    L += ["| Questions | " + " | ".join(head) + " |", "|---|" + "---|" * len(METRICS)]
    for label, group in (("**All answerable**", rows),
                         ("by error code", [results[q["id"]] for q in done if q["id"][0] == "c"]),
                         ("in plain words", [results[q["id"]] for q in done if q["id"][0] == "n"])):
        L.append(f"| {label} | " + " | ".join(mean(group, m) for m in METRICS) + " |")
    checked = [(answers[q["id"]], results[q["id"]]) for q in done if results[q["id"]]["useful"] is not None]
    if checked:
        L += ["", f"Passages sent to the answer model that are useful: **{sum(r['useful'] for _, r in checked)} of "
              f"{sum(len(a['contexts']) for a, _ in checked)}**. Wrong-problem steps (cite only useless passages): "
              f"**{sum(r['off_topic'] for _, r in checked)} of {sum(a['n_steps'] for a, _ in checked)}**."]
    if neg:
        ok = [q["id"] for q in neg if not answers[q["id"]]["n_steps"]]
        L += ["", f"Out of scope, correctly answered \"not found\": **{len(ok)}/{len(neg)}**"
              + ("" if len(ok) == len(neg) else f" (wrong: {', '.join(q['id'] for q in neg if q['id'] not in ok)})") + "."]
    if extractive:
        L += ["", f"Not judged because the answer model failed and the app copied manual sentences instead: {', '.join(extractive)}."]
    L += ["", "## Per question", "", "| Question | " + " | ".join(head)
          + " | Useful passages | Wrong-problem steps | Sources listed but not cited |", "|---|" + "---|" * (len(METRICS) + 3)]
    for q in done + [p for p in photo if p["id"] in results]:
        a, r, note = answers[q["id"]], results[q["id"]], " (photo, not in the averages)" if q.get("photo") else ""
        L.append(f"| {q['id']}: {q['text'] or q['asked']}{note} | "
                 + " | ".join(cell(r["scores"][m]) for m in METRICS)
                 + (" | – | – " if r["useful"] is None else f" | {r['useful']} of {len(a['contexts'])} | {r['off_topic']} of {a['n_steps']}")
                 + f" | {len(a['not_cited'])} of {len(a['context_ids']) + len(a['image_only'])} |")
    L += ["", "## What the judge objected to", ""]
    for q in done + [p for p in photo if p["id"] in results]:
        items = results[q["id"]]["why"] + [f"page listed only because it looks like the photo: `{i}`"
                                           for i in answers[q["id"]]["image_only"]]
        if items:
            L += [f"**{q['id']}: {q['text'] or q['asked']}**", ""] + ["- " + " ".join(i.split()) for i in items] + [""]
    L += ["## Limits of these numbers", "",
          "- The judge is a language model: read the objections above before trusting a low (or a perfect) score.",
          f"- Answers and verdicts come from different models, but if both are from one family (`{answer_model()}`, `{model}`) "
          "they may share blind spots.",
          "- A step copied correctly from the entry of a DIFFERENT problem counts as faithful, and context precision stays "
          "at 1.00 when the useless passage is ranked last (it only checks the order). Hence the extra columns.",
          "- Answer relevancy is a cosine similarity of bge-small vectors. Compare it between runs, not with other projects.",
          "- The questions were also used to tune the retrieval thresholds, so the results are optimistic.", ""]
    return "\n".join(L)


# --------------------------------------------------------------------------- #
def api_key() -> str:
    if os.environ.get("GROQ_API_KEY"):
        return os.environ["GROQ_API_KEY"]
    env = ROOT / ".env"
    m = re.search(r"^\s*GROQ_API_KEY\s*=\s*['\"]?([^\s'\"#]+)", env.read_text(), re.M) if env.exists() else None
    return m.group(1) if m else ""


def print_plan(questions: list, answers: dict, use_ref) -> None:
    refs = [q for q in questions if not q.get("negative")]
    n_ctx = lambda q: len(answers.get(q["id"], {}).get("contexts") or [0] * 4)      # noqa: E731  (not asked yet: assume 4)
    now = sum(3 + (n_ctx(q) + 1 if use_ref(q) else 0) for q in refs)
    full = sum(3 + n_ctx(q) + 1 for q in refs)
    print(f"Questions: {len(questions)} ({sum(bool(q.get('negative')) for q in questions)} out of scope, "
          f"{sum(bool(q.get('photo')) for q in questions)} with a photo)")
    print(f"References: {sum(bool(q['reference']) for q in refs)}/{len(refs)} written, {sum(q['approved'] for q in refs)} approved")
    print(f"Judge: about {now} calls and {now * 1500:,} tokens, minus verdicts already stored.")
    if now < full:
        print(f"       Without the context metrics of {sum(not use_ref(q) for q in refs)} questions whose reference is not "
              f"approved. With all of them: about {full} calls and {full * 1500:,} tokens.")
    print("Compare with your daily limits at console.groq.com/settings/limits: above them, it takes more than one day.")


def main() -> None:
    ap = argparse.ArgumentParser(description="RAGAS evaluation of HomeFix answers")
    ap.add_argument("--only", default="", help="question ids, e.g. c1,n3")
    ap.add_argument("--run", default="baseline", help="name of this run (default: baseline)")
    ap.add_argument("--fresh", action="store_true", help="ask the app again instead of using the saved answers")
    ap.add_argument("--include-drafts", action="store_true", help="also use reference answers that are not approved")
    ap.add_argument("--plan", action="store_true", help="show what would run; no calls")
    ap.add_argument("--judge-model", default=JUDGE_MODEL)
    ap.add_argument("--judge-url", default=JUDGE_URL, help="any OpenAI-compatible API")
    ap.add_argument("--rpm", type=int, default=10, help="judge requests per minute (default 10)")
    args = ap.parse_args()
    if not re.fullmatch(r"[\w-]+", args.run):
        sys.exit("--run: letters, digits, _ and - only")
    if args.judge_model == answer_model():
        sys.exit(f"The judge must not be the model that writes the answers ({answer_model()}).")

    questions = load_questions(args.only)
    use_ref = lambda q: bool(q["reference"]) and (q["approved"] or args.include_drafts)      # noqa: E731
    folder = OUT / args.run
    path = folder / "answers.json"
    if args.plan:
        print_plan(questions, json.loads(path.read_text()) if path.exists() else {}, use_ref)
        return
    key = api_key()
    if not key:
        sys.exit("No GROQ_API_KEY. Create a key at console.groq.com/keys, then: export GROQ_API_KEY=...")

    folder.mkdir(parents=True, exist_ok=True)
    answers = collect(questions, path, args.fresh)
    cached = [q["id"] for q in questions if answers.get(q["id"], {}).get("cached")]
    if cached:
        print(f"   Note: {len(cached)} answers came from the app's answer cache ({', '.join(cached)}). After changing the prompt "
              "or the model,\n   empty it first: sqlite3 data/homefix.db 'DELETE FROM answer_cache'  and use --fresh.")

    todo = [q for q in questions if not q.get("negative") and q["id"] in answers and answers[q["id"]]["mode"] != "extractive"]
    skipped = [q["id"] for q in todo if not use_ref(q)]
    if skipped:
        print(f"   {len(skipped)} questions have no approved reference: context precision and recall are left out for them.")
    print(f"2. Judge: {len(todo)} questions with {args.judge_model}")
    judge = make_judge(key, args.judge_model, args.judge_url, args.rpm)
    metrics, results, stopped = make_metrics(judge), {}, None
    for q in todo:
        try:
            results[q["id"]] = judge_one(q, answers[q["id"]], metrics, judge, use_ref(q))
        except DailyLimit as e:
            stopped = e
            break
        except Exception as e:                 # this question stays open; the next run tries it again
            print(f"   {q['id']:4} ERROR {str(e)[:140]}")
            continue
        s = results[q["id"]]["scores"]
        print(f"   {q['id']:4} " + "  ".join(f"{m.replace('_', ' ')} {'–' if s[m] is None else format(s[m], '.2f')}" for m in METRICS)
              + f"   [{judge.calls} calls, {judge.tokens:,} tokens]", flush=True)

    text = report(args.run, questions, answers, results, args.judge_model, args.include_drafts)
    if args.only:                              # a test with a few questions must not replace the full report
        print("\n" + text)
    else:
        out = ROOT / "docs" / ("EVAL_RAGAS.md" if args.run == "baseline" else f"EVAL_RAGAS_{args.run}.md")
        out.write_text(text)
        (folder / "scores.json").write_text(json.dumps(results, indent=1, ensure_ascii=False))
        print(f"3. Report: {out.relative_to(ROOT)}")
    if stopped:
        print(f"\nStopped: the judge's daily limit is reached ({stopped}). Everything so far is saved.\n"
              "Run the same command again later: it continues where it stopped.")


if __name__ == "__main__":
    main()
