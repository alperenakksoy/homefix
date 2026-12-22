"""scripts/eval_ragas.py with a fake judge: no network, no quota. Skipped where RAGAS is not installed."""
import importlib.util
import json
from pathlib import Path

import pytest

httpx = pytest.importorskip("httpx")
spec = importlib.util.spec_from_file_location("eval_ragas", Path(__file__).resolve().parents[1] / "scripts/eval_ragas.py")
er = importlib.util.module_from_spec(spec)
spec.loader.exec_module(er)

RES = {"diagnosis": "I read E21 on your display. The intake is covered. (No Beko manual is available; these steps come from a similar model's manual.)",
       "steps": [{"text": "Rearrange the dishware.", "citations": ["manual:b:p44"]},
                 {"text": "Power cycle the dishwasher.", "citations": ["manual:b:p41"]}],
       "manual_evidence": [
           {"id": "manual:b:p44", "manual_name": "Bosch B", "page": 44, "section": "Faults", "text": "E:21-30 Rearrange the dishware."},
           {"id": "manual:b:p41", "manual_name": "Bosch B", "page": 41, "section": "Faults", "text": "Appliance frozen: pull the plug."},
           {"id": "manual:b:p60", "manual_name": "Bosch B", "page": 60, "section": "Looks like your photo"}],
       "forum_evidence": [], "answer_mode": "llm", "cached": False}
Q = {"id": "c1", "text": "E21?", "asked": "E21?", "reference": "Rearrange the dishware.", "approved": True}


def test_sample_has_only_what_the_llm_saw_and_wrote():
    a = er.to_sample(RES)
    assert a["answer"] == "The intake is covered.\n1. Rearrange the dishware.\n2. Power cycle the dishwasher."
    assert a["context_ids"] == ["manual:b:p44", "manual:b:p41"] and "p.44" in a["contexts"][0]
    assert a["image_only"] == ["manual:b:p60"] == a["not_cited"]


def test_pacer_respects_requests_and_tokens_per_minute():
    now, sent = [0.0], []
    pacer = er.Pacer(3, 1000, clock=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s))
    for tokens in (100, 100, 100, 100, 900, 900):
        pacer.wait(tokens)
        sent.append((now[0], tokens))
    for t, _ in sent:
        window = [n for u, n in sent if t - 60 < u <= t]
        assert len(window) <= 3 and sum(window) <= 1000


def fake_judge(monkeypatch, tmp_path, handler):
    pytest.importorskip("ragas")
    monkeypatch.setattr(er, "OUT", tmp_path)
    return er.make_judge("k", "big-model", "http://judge/v1", 1000, httpx.MockTransport(handler), sleep=lambda s: None)


def reply(content, **headers):
    return httpx.Response(200, headers=headers, json={"choices": [{"message": {"content": json.dumps(content)}}],
                                                      "usage": {"total_tokens": 10}})


def verdicts(request):
    """Answers each RAGAS prompt like a judge would for RES."""
    p = json.loads(request.content)["messages"][0]["content"]
    last = p[p.rindex("Input:"):]
    if "AnswerRelevanceOutput" in p:
        return reply({"question": "E21?", "noncommittal": 0})
    if "ContextRecallOutput" in p:
        return reply({"classifications": [{"statement": "Rearrange the dishware.", "reason": "p44", "attributed": 1}]})
    if "NLIStatementOutput" in p:
        return reply({"statements": [{"statement": "Rearrange.", "reason": "yes", "verdict": 1},
                                     {"statement": "Call Bosch.", "reason": "not there", "verdict": 0}]})
    if "StatementGeneratorOutput" in p:
        return reply({"statements": ["Rearrange.", "Call Bosch."]})
    assert "ContextPrecisionOutput" in p
    return reply({"reason": "other problem" if "frozen" in last else "ok", "verdict": 0 if "frozen" in last else 1})


def test_scores_and_reasons_then_everything_from_the_cache(monkeypatch, tmp_path):
    judge = fake_judge(monkeypatch, tmp_path, verdicts)
    a = er.to_sample(RES)
    r = er.judge_one(Q, a, er.make_metrics(judge, embed=lambda t: [1.0, 0.0]), judge, use_ref=True)
    assert r["scores"] == {"context_precision": 1.0, "context_recall": 1.0, "faithfulness": 0.5, "answer_relevancy": 1.0}
    assert any("manual:b:p41" in w for w in r["why"]) and any("Call Bosch." in w for w in r["why"])
    assert r["useful"] == 1 and r["off_topic"] == 1      # the E21 weakness: precision is 1.0, this shows it
    assert judge.calls == 6                    # 2 passages + recall + 2 for faithfulness + relevancy

    def no_calls(request):
        raise AssertionError("a stored verdict was asked again")
    judge = fake_judge(monkeypatch, tmp_path, no_calls)
    assert er.judge_one(Q, a, er.make_metrics(judge, embed=lambda t: [1.0, 0.0]), judge, use_ref=True) == r


def test_no_approved_reference_or_no_evidence(monkeypatch, tmp_path):
    judge = fake_judge(monkeypatch, tmp_path, verdicts)
    metrics = er.make_metrics(judge, embed=lambda t: [1.0, 0.0])
    s = er.judge_one(Q, er.to_sample(RES), metrics, judge, use_ref=False)["scores"]
    assert s["context_precision"] is None and s["context_recall"] is None and s["faithfulness"] == 0.5
    nothing = er.to_sample({"diagnosis": "I could not find this problem.", "answer_mode": "no_evidence"})
    s = er.judge_one(Q, nothing, metrics, judge, use_ref=True)["scores"]
    assert s == {"context_precision": 0.0, "context_recall": 0.0, "faithfulness": None, "answer_relevancy": 0.0}


def test_minute_limit_waits_daily_limit_stops_and_bad_json_is_asked_again(monkeypatch, tmp_path):
    from ragas.metrics.collections.faithfulness.util import StatementGeneratorOutput as Out
    replies = [httpx.Response(429, headers={"retry-after": "7"}, text="tokens per minute (TPM)"),
               httpx.Response(400, text='{"error":{"code":"json_validate_failed"}}'), reply({"statements": ["ok"]}),
               httpx.Response(429, headers={"retry-after": "60"}, text="tokens per day (TPD)")]
    judge = fake_judge(monkeypatch, tmp_path, lambda r: replies.pop(0))
    assert judge.generate("p", Out).statements == ["ok"]
    with pytest.raises(er.DailyLimit):
        judge.generate("another prompt", Out)
    assert judge.generate("p", Out).statements == ["ok"]      # stored before the limit
