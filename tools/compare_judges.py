"""
Do two fact-checker models agree? Re-checks the saved answers of a benchmark
run with a second judge and compares, answer by answer, whether each judge
found at least one unsupported claim.

Usage (from the repo root):
    python tools/compare_judges.py eval/results/<run-folder> --judge gpt-oss-120b
"""
import argparse
import json
import statistics
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from trustmed.config import settings  # noqa: E402
from trustmed.verify import FactChecker  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--judge", default="gpt-oss-120b")
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()

    from openai import OpenAI
    s = settings()
    checker = FactChecker(OpenAI(base_url=s.llm_base_url, api_key=s.llm_api_key, timeout=600),
                          model=args.judge)
    folder = Path(args.folder)
    rows = [json.loads(x) for x in (folder / "results.jsonl").read_text(encoding="utf-8").splitlines() if x]
    usable = [r for r in rows if r.get("answer") and r.get("fact_check")
              and not r["fact_check"].get("error")
              and not any(isinstance(t["result"].get("truncated"), str) for t in r["tool_calls"])]
    print(f"Re-checking {len(usable)} of {len(rows)} answers with {args.judge} "
          f"(skipped answers whose saved tool results were cut short)")

    def check(r):
        ev = [{"tool": t["name"], "arguments": t["arguments"], "result": t["result"]}
              for t in r["tool_calls"]]
        return r, checker.check(r["question"], r["answer"], ev)

    with ThreadPoolExecutor(args.workers) as pool:
        pairs = list(pool.map(check, usable))

    agree, disagreements, secs_a, secs_b = 0, [], [], []
    for r, vb in pairs:
        a_flag = any(c["verdict"] != "supported" for c in r["fact_check"]["claims"])
        b_flag = bool(vb.unsupported)
        secs_a.append(r["fact_check"]["seconds"])
        secs_b.append(vb.seconds)
        if a_flag == b_flag:
            agree += 1
        else:
            disagreements.append({
                "id": r["id"], "answer": r["answer"][:400],
                "judge_a": r["fact_check"]["judge"],
                "a_unsupported": [c["claim"] for c in r["fact_check"]["claims"]
                                  if c["verdict"] != "supported"],
                "b_unsupported": [c.claim for c in vb.unsupported]})
    n = len(pairs)
    print(f"\nAgreement on 'does this answer contain an unsupported claim?': {agree}/{n} "
          f"({100 * agree / n:.0f}%)")
    print(f"Median fact-check time: {rows[0]['fact_check']['judge']} "
          f"{statistics.median(secs_a):.1f}s vs {args.judge} {statistics.median(secs_b):.1f}s")
    for d in disagreements:
        print(f"\n- {d['id']}\n  {d['judge_a']} flagged: {d['a_unsupported'] or 'nothing'}\n"
              f"  {args.judge} flagged: {d['b_unsupported'] or 'nothing'}")
    out = folder / f"judge_compare_{args.judge}.json"
    out.write_text(json.dumps({"judge_b": args.judge, "n": n, "agree": agree,
                               "disagreements": disagreements}, indent=2), encoding="utf-8")
    print(f"\nSaved to {out}")


if __name__ == "__main__":
    main()
