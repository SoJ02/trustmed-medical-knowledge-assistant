"""Offline tests for the fact-checker (trustmed/verify.py) with a pretend judge model."""
import json
from types import SimpleNamespace as NS

from trustmed.verify import FactChecker


class FakeJudge:
    def __init__(self, replies, reject_reasoning=False):
        self.replies = list(replies)
        self.reject_reasoning = reject_reasoning
        self.sent = []
        self.chat = NS(completions=NS(create=self.create))

    def create(self, **kwargs):
        self.sent.append(kwargs)
        if self.reject_reasoning and "reasoning_effort" in kwargs:
            raise ValueError("reasoning_effort not supported")
        return NS(choices=[NS(message=NS(content=self.replies.pop(0)))])


CLAIMS = {"claims": [
    {"claim": "The generic for Zestril is lisinopril", "verdict": "supported", "reason": "in evidence"},
    {"claim": "Lisinopril is an ACE inhibitor", "verdict": "unsupported", "reason": "no class data"},
]}


def test_counts_supported_and_unsupported():
    v = FactChecker(FakeJudge([json.dumps(CLAIMS)]), model="judge").check("q", "a", [{"x": 1}])
    assert v.supported == 1 and len(v.claims) == 2
    assert [c.claim for c in v.unsupported] == ["Lisinopril is an ACE inhibitor"]
    assert v.support_rate == 0.5 and v.error is None


def test_parses_json_inside_code_fences_and_thinking():
    reply = "<think>let me see</think>```json\n" + json.dumps(CLAIMS) + "\n```"
    v = FactChecker(FakeJudge([reply]), model="judge").check("q", "a", [])
    assert len(v.claims) == 2


def test_retries_once_on_bad_json():
    v = FactChecker(FakeJudge(["not json at all", json.dumps(CLAIMS)]), model="j").check("q", "a", [])
    assert len(v.claims) == 2 and v.error is None


def test_reports_error_after_two_bad_replies():
    v = FactChecker(FakeJudge(["nope", "still nope"]), model="j").check("q", "a", [])
    assert v.claims == [] and v.error


def test_no_claims_means_no_support_rate():
    v = FactChecker(FakeJudge(['{"claims": []}']), model="j").check("q", "I can't help.", [])
    assert v.support_rate is None


def test_falls_back_when_reasoning_effort_rejected():
    judge = FakeJudge([json.dumps(CLAIMS)], reject_reasoning=True)
    v = FactChecker(judge, model="j").check("q", "a", [])
    assert len(v.claims) == 2 and "reasoning_effort" not in judge.sent[-1]


def test_unknown_verdicts_count_as_unsupported():
    reply = json.dumps({"claims": [{"claim": "x", "verdict": "partially"}]})
    v = FactChecker(FakeJudge([reply]), model="j").check("q", "a", [])
    assert v.support_rate == 0.0
