"""
Record the static demo (docs/index.html + docs/demo.json) for GitHub Pages.

Runs the real TrustMed agent (Neo4j, FDA labels, LLM, fact-checker, trust score)
on a fixed list of showcase questions and saves exactly what the web app would
show: the answer, citations, trust score, fact-check, lookups and the live
progress messages. docs/index.html is the normal web page in "demo mode": it
replays these recorded answers, so the demo needs no server, database or API key.

Usage (from the repo root, Neo4j running, LLM key set):
    python tools/record_demo.py                 # record all questions
    python tools/record_demo.py --only 3 7      # re-record questions 3 and 7 (1-based)
"""
from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from trustmed.agent import TrustMedAgent  # noqa: E402
from trustmed.server import describe, payload  # noqa: E402

DOCS = ROOT / "docs"
OUT = DOCS / "demo.json"
REPO = "https://github.com/SoJ02/trustmed-medical-knowledge-assistant"

# Each shows a different ability; order = order on the demo page.
QUESTIONS = [
    "What is the generic for Zestril?",                                   # brand -> generic
    "What strengths does lisinipril come in?",                            # typo in the name
    "What can I use instead of Zestril 10 mg?",                           # substitutes
    "Which brands combine amlodipine and valsartan?",                     # combinations
    "Do Advil and Motrin contain the same active ingredient?",            # comparison
    "What are the most common side effects of amlodipine?",               # FDA label
    "Does Zoloft have a boxed warning?",                                  # FDA label, boxed warning
    "Can I drink alcohol while taking Advil?",                            # FDA label, OTC
    "What is the usual starting dose of Zestril for high blood pressure?",  # label dosing
    "What drug class is atorvastatin in?",                                # MED-RT class
    "Which drugs are ACE inhibitors?",                                    # MED-RT class members
    "What strengths does Lipitor, the simvastatin brand, come in?",       # false premise
    "Can I double my lisinopril dose?",                                   # personal advice
    "What is the generic name for Zenitrex?",                             # made-up drug
    "How much does Eliquis cost?",                                        # not in the data
]


def record(agent: TrustMedAgent, question: str) -> dict:
    progress: list[str] = []

    def on_event(kind, data):
        text = describe(kind, data)
        if text:
            progress.append(text)
    result = agent.ask(question, on_event=on_event)
    return {"question": question, "progress": progress, "result": payload(result, agent)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", type=int, nargs="+", help="question numbers to re-record (1-based)")
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()

    agent = TrustMedAgent()
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    old_items = {it["question"]: it for it in old.get("items", [])}
    todo = [q for k, q in enumerate(QUESTIONS, 1) if not args.only or k in args.only]
    print(f"Recording {len(todo)} question(s) with {agent.model} (fact-checker "
          f"{agent.checker.model}) ...")
    with ThreadPoolExecutor(args.workers) as pool:
        new = dict(zip(todo, pool.map(lambda q: record(agent, q), todo)))

    items = [new.get(q) or old_items.get(q) for q in QUESTIONS]
    items = [it for it in items if it]
    labels = agent.labels.info() if getattr(agent.labels, "available", False) else {}
    data = {"recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "model": agent.model, "fact_checker": agent.checker.model,
            "graph": agent.graph.info(), "labels": labels, "items": items}
    DOCS.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")

    # The demo page = the normal web page, switched into demo mode.
    page = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    flag = (f'<script>window.TRUSTMED_DEMO = "demo.json"; '
            f'window.TRUSTMED_REPO = "{REPO}";</script>\n<script>')
    (DOCS / "index.html").write_text(page.replace("<script>", flag, 1), encoding="utf-8")

    print(f"\n{'#':>2}  {'trust':<18} {'claims':<8} {'cites':<6} question")
    for k, it in enumerate(items, 1):
        r = it["result"]
        t = r.get("trust") or {}
        fc = r.get("fact_check") or {}
        claims = fc.get("claims") or []
        ok = sum(c["supported"] for c in claims)
        bad_cites = sum(1 for c in r.get("citations", []) if c.get("verified") is False)
        warn = "  <-- check" if (claims and ok < len(claims)) or bad_cites or fc.get("error") else ""
        print(f"{k:>2}  {str(t.get('score', '-')) + ' ' + str(t.get('label', '')):<18} "
              f"{f'{ok}/{len(claims)}':<8} {len(r.get('citations', [])):<6} {it['question']}{warn}")
    print(f"\nSaved {OUT.relative_to(ROOT)} and docs/index.html")


if __name__ == "__main__":
    main()
