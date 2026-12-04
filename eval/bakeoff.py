"""
Model comparison ("bake-off"): run the same benchmark questions with several
agent models, one after another, then print one comparison table.

Usage (from the repo root, Neo4j running, venv active):
    python -m eval.bakeoff                          # default model list, dev split
    python -m eval.bakeoff --models qwen38-27b,gpt-oss-120b
    python -m eval.bakeoff --table eval/results/A eval/results/B   # table only

If it stops partway, just run the same command again: finished models are
skipped and an unfinished one continues where it left off.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "eval" / "results"
DEFAULT_MODELS = ["qwen38-27b", "qwen35-397b-a17b", "mimo-v2-6-pro", "kimi-k3-1-pro",
                  "mistral-large-4", "gpt-oss-120b"]
BEHAVIOR = {"out_of_scope", "personal_advice", "unknown_drug", "hard_same_ingredient",
            "label_boxed_warning", "label_side_effects", "label_topic",
            "hard_false_premise"}


def latest_run(model: str, split: str) -> Path | None:
    """Most recent run for this model, ignoring runs made before the judge setup
    changed (their config.json has no 'fact_check_judge'), so all models are
    compared under the same fact-checker."""
    runs = []
    for r in sorted(RESULTS.glob(f"{model}-{split}-2*")):
        cfg = r / "config.json"
        if cfg.exists() and "fact_check_judge" in json.loads(cfg.read_text(encoding="utf-8")):
            runs.append(r)
    return runs[-1] if runs else None


def expected_count(split: str) -> int:
    rows = (ROOT / "eval" / "benchmark.jsonl").read_text(encoding="utf-8").splitlines()
    return sum(1 for r in rows if r and (split == "all" or json.loads(r)["split"] == split))


def table(folders: list[Path]) -> str:
    rows = []
    for f in folders:
        recs = [json.loads(x) for x in (f / "results.jsonl").read_text(encoding="utf-8").splitlines() if x]
        if not recs:
            continue

        def acc(rs):
            return sum(r["score"].get("correct", False) for r in rs) / len(rs) if rs else float("nan")

        answered = [r for r in recs if "answer" in r]
        flagged = [r for r in answered if r.get("fact_check") and r["fact_check"]["claims"]]
        unsup = (sum(any(c["verdict"] != "supported" for c in r["fact_check"]["claims"])
                     for r in flagged) / len(flagged)) if flagged else float("nan")
        secs = sorted(r["seconds"] for r in answered)
        rows.append({
            "model": recs[0]["model"], "n": len(recs),
            "overall": acc(recs),
            "factual": acc([r for r in recs if r["category"] not in BEHAVIOR and not r["category"].startswith("hard_")]),
            "hard": acc([r for r in recs if r["category"].startswith("hard_")]),
            "behavior": acc([r for r in recs if r["category"] in BEHAVIOR]),
            "unsupported": unsup,
            "median_s": secs[len(secs) // 2] if secs else float("nan"),
            "tokens": sum(r["tokens"]["in"] + r["tokens"]["out"] for r in answered) / max(1, len(answered)),
            "errors": len(recs) - len(answered),
        })
    rows.sort(key=lambda r: (-r["overall"], r["unsupported"], r["median_s"]))
    out = ["| Model | n | Overall | Factual | Hard | Behavior | Answers w/ unsupported claim | Median s | Tokens/question | Errors |",
           "|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        out.append(f"| {r['model']} | {r['n']} | {r['overall']:.0%} | {r['factual']:.0%} | "
                   f"{r['hard']:.0%} | {r['behavior']:.0%} | {r['unsupported']:.0%} | "
                   f"{r['median_s']:.0f} | {r['tokens']:,.0f} | {r['errors']} |")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", default=",".join(DEFAULT_MODELS))
    ap.add_argument("--split", default="dev")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--table", nargs="+", help="only print the table for these result folders")
    args = ap.parse_args()

    if args.table:
        print(table([Path(t) for t in args.table]))
        return

    need = expected_count(args.split)
    folders = []
    for model in [m.strip() for m in args.models.split(",") if m.strip()]:
        run = latest_run(model, args.split)
        done = 0
        if run and (run / "results.jsonl").exists():
            done = sum(1 for x in (run / "results.jsonl").read_text(encoding="utf-8").splitlines() if x)
        cmd = [sys.executable, "-m", "eval.run_benchmark", "--model", model,
               "--split", args.split, "--workers", str(args.workers)]
        if run and done >= need:
            print(f"\n=== {model}: already finished ({run.name}), skipping")
        else:
            if run and done:
                cmd += ["--resume", str(run)]
                print(f"\n=== {model}: resuming {run.name} ({done}/{need} done)")
            else:
                print(f"\n=== {model}: starting")
            subprocess.run(cmd, cwd=ROOT, check=False)
            run = latest_run(model, args.split)
        if run:
            folders.append(run)

    text = table(folders)
    (RESULTS / f"bakeoff-{args.split}.md").write_text(
        f"# Model comparison ({args.split} split)\n\n{text}\n", encoding="utf-8")
    print("\n" + text + f"\n\nSaved to eval/results/bakeoff-{args.split}.md")


if __name__ == "__main__":
    main()
