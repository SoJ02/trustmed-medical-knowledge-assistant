"""
Offline tests for the agent loop (trustmed/agent.py).

A pretend model and a pretend graph stand in for Voyager and Neo4j, so these
tests need no network and no database. They check the plumbing: tools get
called with the model's arguments, results go back to the model, citations
are checked, and bad tool calls don't crash anything.
"""
import json
from types import SimpleNamespace as NS

from trustmed.agent import TrustMedAgent, collect_rxcuis


class FakeGraph:
    def __init__(self):
        self.calls = []

    def resolve_drug(self, text, limit=5):
        self.calls.append(("resolve_drug", text))
        return {"ok": True, "candidates": [{"rxcui": "196472", "name": "Zestril",
                                            "kind": "Brand", "confidence": 1.0}]}

    def get_drug_info(self, rxcui):
        self.calls.append(("get_drug_info", rxcui))
        return {"ok": True, "rxcui": rxcui, "name": "Zestril",
                "ingredients": [{"rxcui": "29046", "name": "lisinopril"}]}

    def __getattr__(self, name):  # remaining tools aren't used in these tests
        return lambda **kw: {"ok": True}


def tool_call(call_id, name, args):
    fn = NS(name=name, arguments=json.dumps(args) if isinstance(args, dict) else args)
    return NS(id=call_id, type="function", function=fn)


def message(content=None, tool_calls=None):
    m = NS(content=content, tool_calls=tool_calls)
    m.model_dump = lambda exclude_none=True: {
        "role": "assistant", "content": content,
        "tool_calls": [{"id": c.id, "type": "function",
                        "function": {"name": c.function.name,
                                     "arguments": c.function.arguments}}
                       for c in (tool_calls or [])]}
    return m


class FakeClient:
    """Replays a scripted list of model replies and records what it was sent."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.sent = []
        self.chat = NS(completions=NS(create=self.create))

    def create(self, **kwargs):
        self.sent.append(kwargs)
        msg = self.replies.pop(0)
        return NS(choices=[NS(message=msg)],
                  usage=NS(prompt_tokens=100, completion_tokens=20))


def make_agent(replies):
    graph = FakeGraph()
    client = FakeClient(replies)
    agent = TrustMedAgent(graph=graph, client=client, model="fake-model", verify=False)
    return agent, graph, client


def test_tool_loop_and_grounded_citations():
    agent, graph, client = make_agent([
        message(tool_calls=[tool_call("c1", "resolve_drug", {"text": "Zestril"})]),
        message(tool_calls=[tool_call("c2", "get_drug_info", {"rxcui": "196472"})]),
        message(content="Zestril [rx:196472] contains lisinopril [rx:29046]."),
    ])
    r = agent.ask("What's in Zestril?")
    assert graph.calls == [("resolve_drug", "Zestril"), ("get_drug_info", "196472")]
    assert [c.name for c in r.tool_calls] == ["resolve_drug", "get_drug_info"]
    assert r.cited_rxcuis == ["196472", "29046"]
    assert r.unsupported_citations == [] and r.grounded
    assert r.prompt_tokens == 300 and r.completion_tokens == 60
    # the tool result was sent back to the model with the right call id
    last = client.sent[-1]["messages"]
    assert last[-1]["role"] == "tool" and last[-1]["tool_call_id"] == "c2"


def test_made_up_citation_is_flagged():
    agent, _, _ = make_agent([
        message(tool_calls=[tool_call("c1", "resolve_drug", {"text": "Zestril"})]),
        message(content="Zestril [rx:196472] also contains aspirin [rx:1191]."),
    ])
    r = agent.ask("What's in Zestril?")
    assert r.unsupported_citations == ["1191"] and not r.grounded


def test_no_citations_is_not_grounded():
    agent, _, _ = make_agent([message(content="Lisinopril is an ACE inhibitor."),
                              message(content="Lisinopril is an ACE inhibitor.")])
    r = agent.ask("What is lisinopril?")
    assert r.tool_calls == [] and not r.grounded


def test_answer_without_lookup_gets_a_reminder():
    agent, graph, client = make_agent([
        message(content="Zoloft has a boxed warning."),          # from memory
        message(tool_calls=[tool_call("c1", "resolve_drug", {"text": "Zestril"})]),
        message(content="Zestril [rx:196472] ..."),
    ])
    r = agent.ask("Does Zestril have a boxed warning?")
    assert graph.calls == [("resolve_drug", "Zestril")] and r.answer.startswith("Zestril")
    assert any("without calling any tool" in str(m.get("content"))
               for m in client.sent[1]["messages"])


def test_bad_tool_calls_return_errors_not_crashes():
    agent, _, _ = make_agent([
        message(tool_calls=[tool_call("c1", "no_such_tool", {}),
                            tool_call("c2", "resolve_drug", "{not json"),
                            tool_call("c3", "get_drug_info", {"wrong_arg": 1})]),
        message(content="Sorry, I could not look that up."),
    ])
    r = agent.ask("?")
    errors = [c.result["error"] for c in r.tool_calls]
    assert "Unknown tool" in errors[0]
    assert "Could not read tool arguments" in errors[1]
    assert "Bad arguments" in errors[2]


def test_step_limit_forces_an_answer():
    looping = [message(tool_calls=[tool_call(f"c{i}", "resolve_drug", {"text": "x"})])
               for i in range(8)]
    agent, _, client = make_agent(looping + [message(content="Best answer so far.")])
    r = agent.ask("loop forever")
    assert r.hit_step_limit and r.answer == "Best answer so far."
    assert "tools" not in client.sent[-1]  # last call offered no tools


def test_thinking_tags_are_removed():
    agent, _, _ = make_agent([message(content="<think>hmm</think>Final answer."),
                              message(content="<think>ok</think>Final answer.")])
    assert agent.ask("q").answer == "Final answer."


def test_collect_rxcuis_walks_nested_results():
    data = {"rxcui": "1", "items": [{"generic_rxcui": "2"}, {"name": "x", "rxcui": 3}]}
    assert collect_rxcuis(data) == {"1", "2", "3"}


def test_fact_checker_runs_after_the_answer():
    graph = FakeGraph()
    client = FakeClient([
        message(tool_calls=[tool_call("c1", "resolve_drug", {"text": "Zestril"})]),
        message(content="Zestril [rx:196472] is an ACE inhibitor."),
    ])
    verdicts = {"claims": [{"claim": "Zestril is an ACE inhibitor", "verdict": "unsupported"}]}
    judge = FakeClient([message(content=json.dumps(verdicts))])
    agent = TrustMedAgent(graph=graph, client=client, model="m",
                          judge_client=judge, judge_model="judge-model")
    r = agent.ask("What is Zestril?")
    assert r.grounded  # the one citation is real...
    assert r.verification.support_rate == 0.0  # ...but the claim itself is not backed
    # the judge saw the tool results as evidence
    judge_input = judge.sent[0]["messages"][1]["content"]
    assert "resolve_drug" in judge_input and "196472" in judge_input


def test_empty_final_answer_gets_one_more_try():
    agent, _, client = make_agent([
        message(tool_calls=[tool_call("c1", "resolve_drug", {"text": "Zestril"})]),
        message(content=""),
        message(content="Zestril [rx:196472] contains lisinopril."),
    ])
    r = agent.ask("What's in Zestril?")
    assert r.answer.startswith("Zestril")
    assert "final answer" in client.sent[-1]["messages"][-1]["content"]


def test_model_never_fact_checks_itself():
    from trustmed.verify import BACKUP_JUDGE, DEFAULT_JUDGE
    agent = TrustMedAgent(graph=FakeGraph(), client=FakeClient([]), model=DEFAULT_JUDGE)
    assert agent.checker.model == BACKUP_JUDGE
    other = TrustMedAgent(graph=FakeGraph(), client=FakeClient([]), model="qwen38-27b")
    assert other.checker.model == DEFAULT_JUDGE


def _judge_reply(*verdicts):
    return message(content=json.dumps({"claims": [
        {"claim": c, "verdict": v, "reason": "test"} for c, v in verdicts]}))


def test_check_then_fix_removes_flagged_claims():
    client = FakeClient([
        message(tool_calls=[tool_call("c1", "resolve_drug", {"text": "Zestril"})]),
        message(content="Zestril [rx:196472] contains lisinopril. It is an ACE inhibitor."),
        message(content="Zestril [rx:196472] contains lisinopril."),   # the rewrite
    ])
    judge = FakeClient([
        _judge_reply(("Zestril contains lisinopril", "supported"),
                     ("It is an ACE inhibitor", "unsupported")),
        _judge_reply(("Zestril contains lisinopril", "supported")),
    ])
    agent = TrustMedAgent(graph=FakeGraph(), client=client, model="m", judge_client=judge,
                          judge_model="j", revise=True)
    r = agent.ask("What is Zestril?")
    assert r.revised and "ACE" not in r.answer and "ACE" in r.original_answer
    assert r.verification.support_rate == 1.0
    assert r.trust is not None and r.cited_rxcuis == ["196472"]
    rewrite_request = client.sent[-1]["messages"][1]["content"]
    assert "It is an ACE inhibitor" in rewrite_request and "EVIDENCE" in rewrite_request


def test_check_then_fix_keeps_original_if_rewrite_does_not_help():
    client = FakeClient([
        message(tool_calls=[tool_call("c1", "resolve_drug", {"text": "Zestril"})]),
        message(content="Zestril is an ACE inhibitor."),
        message(content="Zestril is an ACE inhibitor drug."),
    ])
    judge = FakeClient([_judge_reply(("Zestril is an ACE inhibitor", "unsupported")),
                        _judge_reply(("Zestril is an ACE inhibitor drug", "unsupported"))])
    agent = TrustMedAgent(graph=FakeGraph(), client=client, model="m", judge_client=judge,
                          judge_model="j", revise=True)
    r = agent.ask("What is Zestril?")
    assert not r.revised and r.answer == "Zestril is an ACE inhibitor."


def test_no_rewrite_when_everything_is_supported():
    client = FakeClient([
        message(tool_calls=[tool_call("c1", "resolve_drug", {"text": "Zestril"})]),
        message(content="Zestril [rx:196472] contains lisinopril.")])
    judge = FakeClient([_judge_reply(("Zestril contains lisinopril", "supported"))])
    agent = TrustMedAgent(graph=FakeGraph(), client=client, model="m", judge_client=judge,
                          judge_model="j", revise=True)
    r = agent.ask("What is Zestril?")
    assert not r.revised and len(client.sent) == 2


def test_check_then_fix_rejects_a_rewrite_that_drops_most_of_the_answer():
    long_answer = ("Zestril [rx:196472] contains lisinopril. " * 12) + "It is an ACE inhibitor."
    client = FakeClient([
        message(tool_calls=[tool_call("c1", "resolve_drug", {"text": "Zestril"})]),
        message(content=long_answer),
        message(content="Ask a pharmacist."),          # the rewrite lost almost everything
    ])
    judge = FakeClient([_judge_reply(("It is an ACE inhibitor", "unsupported"))])
    agent = TrustMedAgent(graph=FakeGraph(), client=client, model="m", judge_client=judge,
                          judge_model="j", revise=True)
    r = agent.ask("What is Zestril?")
    assert not r.revised and r.answer == long_answer
    assert len(judge.sent) == 1  # the bad rewrite was not even re-checked


def test_cjk_bracket_citations_are_normalized():
    agent, _, _ = make_agent([
        message(tool_calls=[tool_call("c1", "resolve_drug", {"text": "Zestril"})]),
        message(content="Zestril 【rx:196472】 is a brand."),
    ])
    r = agent.ask("Zestril?")
    assert r.answer == "Zestril [rx:196472] is a brand." and r.cited_rxcuis == ["196472"]
