"""
TrustMed web server (FastAPI).

Run it (from the repo root, Neo4j running, venv active):
    python -m trustmed.server              # then open http://localhost:8000

Endpoints:
    GET  /api/health   graph release, models in use
    POST /api/ask      {"question": "...", "history": [...]} -> a stream of
                       Server-Sent Events: "progress" events while the agent works,
                       then one "result" event with the full answer payload.
    GET  /             the chat page (web/index.html)
"""
from __future__ import annotations

import json
import os
import queue
import threading
from typing import Any

from fastapi import FastAPI
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from .agent import AgentResult, TrustMedAgent
from .config import REPO_ROOT

WEB_DIR = REPO_ROOT / "web"
MAX_QUESTION_CHARS = 1000

app = FastAPI(title="TrustMed", version="1.0")
_agent: TrustMedAgent | None = None
_agent_lock = threading.Lock()


def get_agent() -> TrustMedAgent:
    global _agent
    with _agent_lock:
        if _agent is None:
            _agent = TrustMedAgent()
        return _agent


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)
    history: list[dict[str, str]] = Field(default_factory=list, max_length=12)


# ---------------------------------------------------------------- progress text
def _names(result: dict[str, Any], limit=3) -> str:
    cands = result.get("candidates") or []
    return ", ".join(c["name"] for c in cands[:limit])


def describe(kind: str, data: dict[str, Any]) -> str | None:
    """Turn an agent event into one short, human-readable progress line."""
    if kind == "model":
        return "Thinking about the question…" if data.get("step") == 0 else "Reading the results…"
    if kind == "tool_start":
        try:
            args = json.loads(data.get("raw_arguments") or "{}")
        except json.JSONDecodeError:
            args = {}
        name = data["name"]
        if name == "resolve_drug":
            return f"Looking up “{args.get('text', '')}”"
        labels = {"get_drug_info": "Getting details", "find_products": "Finding products",
                  "find_substitutes": "Finding substitutes", "get_strengths": "Checking strengths",
                  "get_brands": "Finding brands", "get_combination_partners": "Checking combinations",
                  "get_drug_classes": "Checking drug classes (MED-RT)",
                  "find_drugs_in_class": "Finding drugs in the class (MED-RT)",
                  "get_conditions": "Checking what it may treat (MED-RT)",
                  "find_drugs_for_condition": "Finding drugs for the condition (MED-RT)",
                  "search_drug_label": "Reading the FDA label"}
        return labels.get(name, f"Running {name}") + "…"
    if kind == "tool_end":
        r = data.get("result") or {}
        if not r.get("ok", True):
            return "That lookup didn't work; trying another way"
        if data["name"] == "resolve_drug" and r.get("candidates"):
            return f"Matched: {_names(r, 1)}"
        if data["name"] == "search_drug_label" and r.get("label"):
            return f"Found {len(r.get('passages', []))} passages in the label for {r['label']['title']}"
        return None
    if kind == "fact_check":
        return "Fact-checking every claim against the sources…"
    if kind == "revise":
        n = data.get("flagged", 0)
        return f"Removing {n} unsupported statement{'s' if n != 1 else ''}…"
    return None


# ---------------------------------------------------------------- result payload
def _labels_seen(r: AgentResult) -> dict[str, dict[str, Any]]:
    """label_id -> label details, from the search_drug_label results."""
    out = {}
    for c in r.tool_calls:
        label = (c.result or {}).get("label")
        if isinstance(label, dict) and label.get("label_id"):
            out[label["label_id"].lower()] = label
    return out


def _names_seen(r: AgentResult) -> dict[str, str]:
    """RxCUI -> name for every concept that appeared in a tool result, so the page
    can say "searched the label of amlodipine" instead of "of RxCUI 17767"."""
    names: dict[str, str] = {}

    def walk(obj):
        if isinstance(obj, dict):
            rx, nm = obj.get("rxcui"), obj.get("name")
            if isinstance(rx, (str, int)) and isinstance(nm, str):
                names.setdefault(str(rx), nm)
            for v in obj.values():
                walk(v)
        elif isinstance(obj, list):
            for v in obj:
                walk(v)
    for c in r.tool_calls:
        walk(c.result)
    return names


def payload(r: AgentResult, agent: TrustMedAgent) -> dict[str, Any]:
    cites = []
    for rx in r.cited_rxcuis:
        node = agent.graph._node(rx)
        cites.append({"kind": "rx", "id": rx, "rxcui": rx,
                      "name": node["name"] if node else None,
                      "type": node["type"] if node else None,
                      "verified": rx not in r.unsupported_citations})
    seen_labels = _labels_seen(r)
    for lid in getattr(r, "cited_labels", []):
        lab = seen_labels.get(lid, {})
        cites.append({"kind": "label", "id": lid,
                      "name": (f"FDA label: {lab['title']}" if lab.get("title") else None),
                      "type": " · ".join(x for x in (lab.get("type"), lab.get("manufacturer"),
                                                     lab.get("effective_date")) if x) or None,
                      "url": lab.get("url") or f"https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid={lid}",
                      "verified": f"label:{lid}" not in r.unsupported_citations})

    def claims(v):
        return [] if v is None else [{"claim": c.claim, "supported": c.verdict == "supported",
                                      "reason": c.reason} for c in v.claims]
    v = r.verification
    names = _names_seen(r)
    return {
        "answer": r.answer,
        "citations": cites,
        "trust": r.trust,
        "fact_check": None if v is None else {"judge": v.judge_model, "seconds": v.seconds,
                                              "error": v.error, "claims": claims(v)},
        "revised": r.revised,
        "removed": [c["claim"] for c in claims(r.original_verification) if not c["supported"]],
        "steps": [{"tool": c.name, "arguments": c.arguments, "ok": c.result.get("ok", True),
                   "names": names,
                   "seconds": c.seconds} for c in r.tool_calls],
        "model": r.model,
        "seconds": r.seconds,
        "tokens": {"in": r.prompt_tokens, "out": r.completion_tokens},
    }


def sse(event: str, data: Any) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


# ---------------------------------------------------------------- routes
@app.get("/api/health")
def health():
    agent = get_agent()
    return {"ok": True, "graph": agent.graph.info(), "model": agent.model,
            "fact_checker": agent.checker.model if agent.checker else None,
            "check_then_fix": agent.revise}


@app.post("/api/ask")
def ask(req: AskRequest):
    agent = get_agent()
    events: queue.Queue = queue.Queue()
    history = [{"role": m.get("role"), "content": m.get("content", "")}
               for m in req.history if m.get("role") in ("user", "assistant")]

    def work():
        try:
            def on_event(kind, data):
                text = describe(kind, data)
                if text:
                    events.put(("progress", {"text": text}))
            r = agent.ask(req.question.strip(), history=history, on_event=on_event)
            events.put(("result", payload(r, agent)))
        except Exception as e:  # noqa: BLE001
            events.put(("error", {"message": f"Something went wrong: {type(e).__name__}: {e}"}))
        events.put(None)

    threading.Thread(target=work, daemon=True).start()

    def stream():
        while True:
            item = events.get()
            if item is None:
                break
            yield sse(*item)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/")
def index():
    return FileResponse(WEB_DIR / "index.html")


def main():
    import uvicorn
    port = int(os.getenv("PORT", "8000"))
    print(f"TrustMed is running: open http://localhost:{port}  (Ctrl+C to stop)")
    uvicorn.run(app, host=os.getenv("HOST", "127.0.0.1"), port=port)


if __name__ == "__main__":
    main()
