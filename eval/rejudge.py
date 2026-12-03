"""
Fair grounding comparison: re-check the saved answers of several benchmark runs
with ONE neutral fact-checker (a model that is not one of the candidates), so
every model is measured by the same judge with the same instructions.

Usage (from the repo root):
    python -m eval.rejudge --judge glm-5-3 eval/results/<run1> eval/results/<run2> ...
    python -m eval.rejudge --judge glm-5-3 --bakeoff     # the latest run of each bake-off model

Writes rejudge_<judge>.jsonl into each run folder (resumable) and a table to
eval/results/bakeoff-dev-grounding-<judge>.md, with every unsupported claim
listed underneath so a person can check the judge's calls.
"""
from __future__ import annotations

import argparse
import json
import statistics
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from trustmed.config import settings
from trustmed.verify import FactChecker

from .bakeoff import DEFAULT_MODELS, latest_run

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "eval" / "results"


def rejudge_folder(folder: Path, checker: FactChecker, workers: int) -> list[dict]:
    rows = [json.loads(x) for x in (folder / "results.jsonl").read_text(encoding="utf-8").splitlines() if x]
    out = folder / f"rejudge_{checker.model}.jsonl"
    done = {}
    if out.exists():
        for x in out.read_text(encoding="utf-8").splitlines():
            if x:
                d = json.loads(x)
                if not d.get("error"):
                    done[d["id"]] = d
    todo = [r for r in rows if "answer" in r and r["id"] not in done]
    lock = threading.Lock()

    def work(r):
        ev = [{"tool": t["name"], "arguments": t["arguments"], "result": t["result"]}
              for t in r["tool_calls"]]
        v = checker.check(r["question"], r["answer"], ev)
        return {"id": r["id"], "category": r["category"], "error": v.error,
                "truncated_evidence": any(isinstance(t["result"].get("truncated"), str) for t in r["tool_calls"]),
                "claims": [{"claim": c.claim, "verdict": c.verdict, "reason": c.reason}
                           for c in v.claims], "seconds": v.seconds}

    print(f"{folder.name}: {len(todo)} answers to re-check ({len(done)} done)")
    with ThreadPoolExecutor(workers) as pool, open(out, "a", encoding="utf-8") as fh:
        for k, f in enumerate(as_completed([pool.submit(work, r) for r in todo]), 1):
            d = f.result()
            if k % 10 == 0 or k == len(todo):
                print(f"  [{k}/{len(todo)}] checked", flush=True)
            if d["error"]:  # not saved, so a re-run retries it
                print(f"  check failed for {d['id']}: {d['error']}")
                continue
            with lock:
                fh.write(json.dumps(d, ensure_ascii=False) + "\n")
                fh.flush()
            done[d["id"]] = d
    return rows, done


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folders", nargs="*")
    ap.add_argument("--judge", required=True)
    ap.add_argument("--bakeoff", action="store_true", help="use the latest run of each bake-off model")
    ap.add_argument("--latest", help="use the latest run of this model (with --split)")
    ap.add_argument("--split", default="dev")
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()

    folders = [Path(f) for f in args.folders]
    if args.latest:
        run = latest_run(args.latest, args.split)
        if not run:
            raise SystemExit(f"No {args.split} run found for {args.latest}")
        folders.append(run)
    if args.bakeoff:
        folders += [r for m in DEFAULT_MODELS if (r := latest_run(m, "dev"))]
    from openai import OpenAI
    s = settings()
    checker = FactChecker(OpenAI(base_url=s.llm_base_url, api_key=s.llm_api_key, timeout=600),
                          model=args.judge)
    try:  # fail fast on a wrong model name instead of "checking" hundreds of answers
        checker.client.chat.completions.create(
            model=args.judge, messages=[{"role": "user", "content": "Reply with OK."}],
            max_tokens=20)
    except Exception as e:  # noqa: BLE001
        raise SystemExit(f"Can't use judge '{args.judge}': {e}")

    table, details = [], []
    for folder in folders:
        rows, judged = rejudge_folder(folder, checker, args.workers)
        model = rows[0]["model"]
        if model == args.judge:
            print(f"  (warning: {model} is being judged by itself)")
        answered = [r for r in rows if "answer" in r]
        flagged = [judged[r["id"]] for r in answered if r["id"] in judged
                   and any(c["verdict"] != "supported" for c in judged[r["id"]]["claims"])]
        n_claims = sum(len(judged[r["id"]]["claims"]) for r in answered if r["id"] in judged)
        n_unsup = sum(sum(c["verdict"] != "supported" for c in d["claims"]) for d in flagged)
        table.append({
            "model": model,
            "accuracy": sum(r["score"].get("correct", False) for r in rows) / len(rows),
            "flagged": len(flagged) / len(answered),
            "unsup_claims": n_unsup, "claims": n_claims,
            "median_s": statistics.median(r["seconds"] for r in answered),
            "errors": sum(1 for d in judged.values() if d.get("error")),
        })
        details.append((model, flagged))

    table.sort(key=lambda t: (-t["accuracy"], t["flagged"], t["median_s"]))
    lines = [f"# Grounding comparison (all answers re-checked by `{args.judge}`)", "",
             "| Model | Accuracy | Answers with an unsupported claim | Unsupported / all claims | Median s | Judge errors |",
             "|---|---|---|---|---|---|"]
    for t in table:
        lines.append(f"| {t['model']} | {t['accuracy']:.0%} | {t['flagged']:.0%} | "
                     f"{t['unsup_claims']}/{t['claims']} | {t['median_s']:.0f} | {t['errors']} |")
    lines += ["", "## Every unsupported claim (for a human to double-check)", ""]
    for model, flagged in details:
        lines.append(f"### {model}")
        for d in flagged:
            for c in d["claims"]:
                if c["verdict"] != "supported":
                    lines.append(f"- `{d['id']}`: {c['claim']} — *{c['reason']}*")
        lines.append("")
    name = (f"grounding-{folders[0].name}-{args.judge}.md" if len(folders) == 1
            else f"bakeoff-dev-grounding-{args.judge}.md")
    path = RESULTS / name
    path.write_text("\n".join(lines), encoding="utf-8")
    print("\n" + "\n".join(lines[:4 + len(table)]) + f"\n\nFull report: {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
