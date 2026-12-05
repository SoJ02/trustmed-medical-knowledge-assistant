"""Offline tests for the web server (trustmed/server.py), with a pretend agent."""
import json

import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from tests.test_agent_loop import FakeClient, FakeGraph, message, tool_call  # noqa: E402
from trustmed import server  # noqa: E402
from trustmed.agent import TrustMedAgent  # noqa: E402


class GraphWithNodes(FakeGraph):
    def _node(self, rxcui):
        return {"rxcui": rxcui, "name": {"196472": "Zestril", "29046": "lisinopril"}.get(rxcui),
                "kind": "Brand", "type": "brand name"}

    def info(self):
        return {"ok": True, "rxnorm_release": "2026-11-02"}


@pytest.fixture
def client(monkeypatch):
    fake = FakeClient([
        message(tool_calls=[tool_call("c1", "resolve_drug", {"text": "Zestril"})]),
        message(content="Zestril [rx:196472] contains **lisinopril** [rx:29046]."),
    ])
    agent = TrustMedAgent(graph=GraphWithNodes(), client=fake, model="fake", verify=False)
    monkeypatch.setattr(server, "_agent", agent)
    return TestClient(server.app)


def parse_sse(text):
    events = []
    for block in text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        events.append((lines["event"], json.loads(lines["data"])))
    return events


def test_health(client):
    r = client.get("/api/health").json()
    assert r["ok"] and r["graph"]["rxnorm_release"] == "2026-11-02" and r["model"] == "fake"


def test_ask_streams_progress_then_result(client):
    r = client.post("/api/ask", json={"question": "What is in Zestril?"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    events = parse_sse(r.text)
    kinds = [k for k, _ in events]
    assert kinds[-1] == "result" and "progress" in kinds
    progress = [d["text"] for k, d in events if k == "progress"]
    assert any("Looking up “Zestril”" in t for t in progress)
    result = events[-1][1]
    assert result["answer"].startswith("Zestril")
    assert [c["name"] for c in result["citations"]] == ["Zestril", "lisinopril"]
    assert result["steps"][0]["tool"] == "resolve_drug"


def test_rejects_empty_and_huge_questions(client):
    assert client.post("/api/ask", json={"question": ""}).status_code == 422
    assert client.post("/api/ask", json={"question": "x" * 5000}).status_code == 422


def test_index_page_is_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "TrustMed" in r.text


def test_steps_carry_drug_names_for_the_page():
    from trustmed.agent import AgentResult, ToolCallRecord
    r = AgentResult(question="q", answer="a", model="m")
    r.tool_calls.append(ToolCallRecord("resolve_drug", {"text": "amlodipine"},
                                       {"ok": True, "candidates": [{"rxcui": "17767", "name": "amlodipine"}]}, 0.1))
    r.tool_calls.append(ToolCallRecord("search_drug_label", {"rxcui": "17767"}, {"ok": True}, 0.1))
    p = server.payload(r, TrustMedAgent(graph=GraphWithNodes(), client=FakeClient([]), model="m", verify=False))
    assert p["steps"][1]["names"]["17767"] == "amlodipine"
