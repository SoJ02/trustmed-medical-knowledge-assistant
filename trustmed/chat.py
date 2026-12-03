"""
Chat with TrustMed in the terminal.

Usage (from the repo root, Neo4j running, venv active):
    python -m trustmed.chat                          # interactive; type 'quit' to exit
    python -m trustmed.chat "What is the generic for Zestril?"   # one question
    python -m trustmed.chat --trace "..."            # also show every tool call
    python -m trustmed.chat --model qwen35-397b-a17b "..."   # try another model
"""
from __future__ import annotations

import argparse
import json

from .agent import AgentResult, TrustMedAgent


def show(result: AgentResult, trace: bool) -> None:
    print("\n" + result.answer + "\n")
    print("-" * 60)
    if trace:
        for i, c in enumerate(result.tool_calls, 1):
            out = json.dumps(c.result, ensure_ascii=False)
            print(f"  {i}. {c.name}({json.dumps(c.arguments)})  [{c.seconds}s]")
            print(f"     -> {out[:300]}{'...' if len(out) > 300 else ''}")
    else:
        names = ", ".join(c.name for c in result.tool_calls) or "none"
        print(f"  Tools used: {names}")
    n_cites = len(result.cited_rxcuis) + len(result.cited_labels)
    kinds = f"{len(result.cited_rxcuis)} RxNorm, {len(result.cited_labels)} FDA label"
    if not n_cites:
        print("  Citations: none")
    elif result.unsupported_citations:
        print(f"  Citations: {n_cites} ({kinds}), NOT backed by the lookups: "
              f"{result.unsupported_citations}")
    else:
        print(f"  Citations: {n_cites} ({kinds}), all backed by the lookups")
    for lid in result.cited_labels:
        print(f"    label: https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid={lid}")
    if result.revised:
        ov = result.original_verification
        print(f"  Check-then-fix: the first draft had {len(ov.unsupported)} unsupported "
              f"claim(s), removed before showing this answer:")
        for c in ov.unsupported:
            print(f"    removed: {c.claim}")
    v = result.verification
    if v is not None:
        if v.error:
            print(f"  Fact-check: {v.error}")
        elif not v.claims:
            print(f"  Fact-check: no drug facts to check  [{v.judge_model}, {v.seconds}s]")
        else:
            print(f"  Fact-check: {v.supported}/{len(v.claims)} claims supported by the sources"
                  f"  [{v.judge_model}, {v.seconds}s]")
            for c in v.unsupported:
                print(f"    UNSUPPORTED: {c.claim}  ({c.reason})")
            if trace:
                for c in v.claims:
                    if c.verdict == "supported":
                        print(f"    ok: {c.claim}")
    t = result.trust
    if t:
        print(f"  TRUST: {t['score']}/100 ({t['label']}) - " + "; ".join(t["reasons"]))
    if result.hit_step_limit:
        print("  Note: hit the tool-call step limit")
    print(f"  Model: {result.model} | {result.seconds}s | "
          f"tokens in/out: {result.prompt_tokens}/{result.completion_tokens}")
    print("-" * 60)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("question", nargs="*")
    ap.add_argument("--model")
    ap.add_argument("--trace", action="store_true", help="show every tool call")
    ap.add_argument("--judge", help="model used by the fact-checker")
    ap.add_argument("--no-verify", action="store_true", help="skip the fact-checker")
    ap.add_argument("--no-revise", action="store_true",
                    help="show the first draft even if the fact-checker flags claims")
    args = ap.parse_args()

    agent = TrustMedAgent(model=args.model, verify=not args.no_verify, judge_model=args.judge,
                          revise=False if args.no_revise else None)
    print(f"TrustMed (model: {agent.model}). Not medical advice. Type 'quit' to exit.")
    if args.question:
        show(agent.ask(" ".join(args.question)), args.trace)
        return
    history: list[dict] = []
    while True:
        try:
            q = input("\nYou: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if q.lower() in ("quit", "exit", "q"):
            break
        if not q:
            continue
        r = agent.ask(q, history=history[-6:])  # remember the last few turns
        show(r, args.trace)
        history += [{"role": "user", "content": q}, {"role": "assistant", "content": r.answer}]


if __name__ == "__main__":
    main()
