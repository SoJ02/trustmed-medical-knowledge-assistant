"""
Measure "check, then fix" on saved benchmark answers, without re-asking the
questions: take each saved answer that the live fact-checker flagged, apply the
fix step with the same saved tool results, and compare before vs after with
  - the live fact-checker (what the app sees),
  - the neutral judge (what we report), and
  - the benchmark grader (to make sure fixing didn't break correct answers).

Usage (from the repo root):
    python -m eval.replay_revise                       # latest mimo-v2-6-pro test run
    python -m eval.replay_revise --latest MODEL --split dev

For runs made with check-then-fix switched ON (all runs since Dec 4), use
eval/revise_effect.py instead: it compares the saved first drafts with the
answers shown.
"""
from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from trustmed.agent import KEEP_SHARE, MIN_GUARD_CHARS
from trustmed.config import settings
from trustmed.revise import revise_answer
from trustmed.verify import FactChecker

from .bakeoff import latest_run
from .run_benchmark import load_questions
from .scoring import grade, panel_for

NEUTRAL = "deepseek-v4-1-flash"


def unsupported(claims):
    return [c for c in claims if c["verdict"] != "supported"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--latest", default="mimo-v2-6-pro")
    ap.add_argument("--split", default="test")
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()

    folder = latest_run(args.latest, args.split)
    if not folder:
        raise SystemExit(f"No {args.split} run for {args.latest}")
    cfg = json.loads((folder / "config.json").read_text(encoding="utf-8"))
    rows = [json.loads(x) for x in (folder / "results.jsonl").read_text(encoding="utf-8").splitlines() if x]
    neutral_before = {d["id"]: d for d in (json.loads(x) for x in (
        folder / f"rejudge_{NEUTRAL}.jsonl").read_text(encoding="utf-8").splitlines() if x)}
    questions = {q["id"]: q for q in load_questions("all")}

    from openai import OpenAI
    s = settings()
    client = OpenAI(base_url=s.llm_base_url, api_key=s.llm_api_key, timeout=600)
    live = FactChecker(client, model=cfg["fact_check_judge"])
    neutral = FactChecker(client, model=NEUTRAL)
    graders = panel_for(cfg["model"])

    candidates = [r for r in rows if "answer" in r and r.get("fact_check")
                  and unsupported(r["fact_check"]["claims"])]
    print(f"{folder.name}: {len(candidates)} of {len(rows)} answers were flagged by the live "
          f"fact-checker ({live.model}); replaying check-then-fix with {cfg['model']}")

    def replay(r):
        ev = [{"tool": t["name"], "arguments": t["arguments"], "result": t["result"]}
              for t in r["tool_calls"]]
        flagged = [{"claim": c["claim"], "reason": c["reason"]}
                   for c in unsupported(r["fact_check"]["claims"])]
        new = revise_answer(client, cfg["model"], r["question"], r["answer"], flagged, ev)
        out = {"id": r["id"], "original": r["answer"], "revised": new, "accepted": False}
        if not new or new == r["answer"]:
            return out
        if len(r["answer"]) >= MIN_GUARD_CHARS and len(new) < KEEP_SHARE * len(r["answer"]):
            return out   # same guard as the live agent: the rewrite dropped too much
        v = live.check(r["question"], new, ev)
        out["live_after"] = [c.claim for c in v.unsupported]
        if v.error or len(v.unsupported) >= len(flagged):
            return out
        out["accepted"] = True
        nv = neutral.check(r["question"], new, ev)
        out["neutral_after"] = [c.claim for c in nv.unsupported]
        out["neutral_error"] = nv.error
        out["score_after"] = grade(questions[r["id"]], new, client=client, judge_model=graders)
        return out

    with ThreadPoolExecutor(args.workers) as pool:
        results = list(pool.map(replay, candidates))
    (folder / "revise_replay.jsonl").write_text(
        "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in results), encoding="utf-8")

    by_id = {x["id"]: x for x in results}
    flagged_before = flagged_after = correct_before = correct_after = 0
    for r in rows:
        nb = neutral_before.get(r["id"])
        before_bad = bool(nb and unsupported(nb["claims"]))
        flagged_before += before_bad
        correct_before += bool(r["score"].get("correct"))
        x = by_id.get(r["id"])
        if x and x["accepted"]:
            flagged_after += bool(x["neutral_after"])
            correct_after += bool(x["score_after"].get("correct"))
        else:
            flagged_after += before_bad
            correct_after += bool(r["score"].get("correct"))
    n = len(rows)
    accepted = [x for x in results if x["accepted"]]
    lines = [f"# Check-then-fix replay: {folder.name}", "",
             f"- Answers flagged by the live fact-checker: {len(candidates)} of {n}",
             f"- Rewrites kept (fewer unsupported claims after re-checking): {len(accepted)}",
             "", "| | Before | After check-then-fix |", "|---|---|---|",
             f"| Answers with an unsupported claim (neutral judge `{NEUTRAL}`) | "
             f"{flagged_before}/{n} ({flagged_before / n:.1%}) | **{flagged_after}/{n} ({flagged_after / n:.1%})** |",
             f"| Accuracy | {correct_before}/{n} | {correct_after}/{n} |", "",
             "## What was removed (first 400 characters of each version)", ""]
    for x in accepted:
        lines += [f"### `{x['id']}`", "", "**Before:** " + x["original"][:400].replace("\n", " "),
                  "", "**After:** " + x["revised"][:400].replace("\n", " "), ""]
    out = folder / "revise_replay.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines[:10]) + f"\n\nFull report with before/after examples: {out}")


if __name__ == "__main__":
    main()
