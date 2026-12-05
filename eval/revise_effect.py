"""
How much did "check, then fix" help in a real benchmark run?

The benchmark runs with check-then-fix switched on, and every answer that was
rewritten keeps its first draft (original_answer). This script compares, for
the whole run:
  before = first drafts (what users would have seen without check-then-fix)
  after  = the answers actually shown
using the neutral judge (deepseek) for unsupported claims and the benchmark
grader for correctness. Only the first drafts of rewritten answers need new
checks; the final answers' neutral checks come from the rejudge file.

Usage (from the repo root, after eval.rejudge on the same run):
    python -m eval.revise_effect                          # latest mimo-v2-6-pro test run
    python -m eval.revise_effect --latest MODEL --split dev
"""
from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor

from trustmed.config import settings
from trustmed.verify import FactChecker

from .bakeoff import latest_run
from .run_benchmark import load_questions
from .scoring import grade, panel_for

NEUTRAL = "deepseek-v4-1-flash"


def bad(claims):
    return any(c["verdict"] != "supported" for c in claims)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--latest", default="mimo-v2-6-pro")
    ap.add_argument("--split", default="test")
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    folder = latest_run(args.latest, args.split)
    if not folder:
        raise SystemExit(f"No {args.split} run for {args.latest}")
    rj_path = folder / f"rejudge_{NEUTRAL}.jsonl"
    if not rj_path.exists():
        raise SystemExit(f"Run first: python -m eval.rejudge --judge {NEUTRAL} "
                         f"--latest {args.latest} --split {args.split}")
    cfg = json.loads((folder / "config.json").read_text(encoding="utf-8"))
    rows = [json.loads(x) for x in (folder / "results.jsonl").read_text(encoding="utf-8").splitlines() if x]
    rows = [r for r in rows if "answer" in r]
    after = {d["id"]: d for d in (json.loads(x) for x in rj_path.read_text(encoding="utf-8").splitlines() if x)}
    questions = {q["id"]: q for q in load_questions("all")}

    from openai import OpenAI
    s = settings()
    client = OpenAI(base_url=s.llm_base_url, api_key=s.llm_api_key, timeout=600)
    neutral = FactChecker(client, model=NEUTRAL)
    graders = panel_for(cfg["model"])
    revised = [r for r in rows if r.get("revised") and r.get("original_answer")]
    print(f"{folder.name}: {len(revised)} of {len(rows)} answers were rewritten by check-then-fix; "
          f"checking their first drafts with {NEUTRAL} and the grader...")

    def first_draft(r):
        ev = [{"tool": t["name"], "arguments": t["arguments"], "result": t["result"]}
              for t in r["tool_calls"]]
        v = neutral.check(r["question"], r["original_answer"], ev)
        score = grade(questions[r["id"]], r["original_answer"], client=client, judge_model=graders)
        return r["id"], {"bad": None if v.error else bad([c.__dict__ for c in v.claims]),
                         "correct": bool(score.get("correct"))}

    with ThreadPoolExecutor(args.workers) as pool:
        drafts = dict(pool.map(first_draft, revised))

    n = len(rows)
    live_flagged = sum(1 for r in rows if (r.get("revised") or bad((r.get("fact_check") or {}).get("claims", []))))
    nb_before = nb_after = ok_before = ok_after = unknown = 0
    for r in rows:
        a = after.get(r["id"])
        a_bad = bool(a and bad(a["claims"]))
        nb_after += a_bad
        ok_after += bool(r["score"].get("correct"))
        if r["id"] in drafts:
            d = drafts[r["id"]]
            if d["bad"] is None:
                unknown += 1
            nb_before += bool(d["bad"])
            ok_before += d["correct"]
        else:
            nb_before += a_bad
            ok_before += bool(r["score"].get("correct"))
    lines = [f"# Check-then-fix in the benchmark run: {folder.name}", "",
             f"- Answers flagged by the live fact-checker ({cfg.get('fact_check_judge')}): {live_flagged} of {n}",
             f"- Rewrites kept: {len(revised)}",
             "", "| | First drafts | Answers shown (after check-then-fix) |", "|---|---|---|",
             f"| Answers with an unsupported claim (neutral judge `{NEUTRAL}`) | "
             f"{nb_before}/{n} ({nb_before / n:.1%}) | **{nb_after}/{n} ({nb_after / n:.1%})** |",
             f"| Correct (benchmark grader) | {ok_before}/{n} | {ok_after}/{n} |", ""]
    if unknown:
        lines.append(f"({unknown} first drafts could not be checked because of API errors.)\n")
    out = folder / "revise_effect.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines) + f"\nSaved to {out}")


if __name__ == "__main__":
    main()
