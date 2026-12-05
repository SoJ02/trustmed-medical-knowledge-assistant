"""
Run the benchmark: ask the agent every question, grade the answers, save
everything, and print a summary table.

Usage (from the repo root, Neo4j running, venv active):
    python -m eval.run_benchmark                       # dev set (61 questions)
    python -m eval.run_benchmark --split test          # full test set
    python -m eval.run_benchmark --model qwen35-397b-a17b
    python -m eval.run_benchmark --only hard_          # just the hard questions
    python -m eval.run_benchmark --resume eval/results/<folder>   # continue a run
    python -m eval.run_benchmark --summarize eval/results/<folder> # re-print summary

Each run gets its own folder in eval/results/ with:
    results.jsonl  one line per question: answer, tool calls, fact-check, grade
    summary.json   the numbers
    summary.md     the same as a readable table
"""
from __future__ import annotations

import argparse
import json
import statistics
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

from trustmed.agent import TrustMedAgent
from trustmed.config import settings

from .scoring import grade, panel_for

ROOT = Path(__file__).resolve().parent.parent
BENCHMARK = ROOT / "eval" / "benchmark.jsonl"
RESULTS = ROOT / "eval" / "results"
MAX_TOOL_RESULT_SAVE = 20000


def load_questions(split: str) -> list[dict]:
    qs = [json.loads(line) for line in BENCHMARK.read_text(encoding="utf-8").splitlines() if line]
    return qs if split == "all" else [q for q in qs if q["split"] == split]


def compact(obj, limit=MAX_TOOL_RESULT_SAVE):
    text = json.dumps(obj, ensure_ascii=False)
    return obj if len(text) <= limit else {"truncated": text[:limit]}


def run_one(agent: TrustMedAgent, q: dict, judge_client, judge_model: str) -> dict:
    record = {"id": q["id"], "category": q["category"], "question": q["question"],
              "model": agent.model}
    for attempt in range(3):
        try:
            r = agent.ask(q["question"])
            break
        except Exception as e:  # noqa: BLE001  busy model, timeouts, ...
            record["error"] = f"{type(e).__name__}: {e}"
            time.sleep(20 * (attempt + 1))
    else:
        record["score"] = {"correct": False, "error": True}
        return record
    record.pop("error", None)

    resolves = [{"text": c.arguments.get("text"),
                 "top": (c.result.get("candidates") or [None])[0],
                 "n_candidates": len(c.result.get("candidates") or [])}
                for c in r.tool_calls if c.name == "resolve_drug"]
    v = r.verification
    record.update({
        "answer": r.answer,
        "seconds": r.seconds,
        "tokens": {"in": r.prompt_tokens, "out": r.completion_tokens},
        "hit_step_limit": r.hit_step_limit,
        "tool_calls": [{"name": c.name, "arguments": c.arguments, "seconds": c.seconds,
                        "ok": c.result.get("ok", True), "result": compact(c.result)}
                       for c in r.tool_calls],
        "resolves": resolves,
        "tool_errors": sum(1 for c in r.tool_calls if c.result.get("ok") is False),
        "cited_rxcuis": r.cited_rxcuis,
        "cited_labels": r.cited_labels,
        "unsupported_citations": r.unsupported_citations,
        "fact_check": None if v is None else {
            "judge": v.judge_model, "error": v.error, "seconds": v.seconds,
            "support_rate": v.support_rate,
            "claims": [{"claim": c.claim, "verdict": c.verdict, "reason": c.reason}
                       for c in v.claims]},
    })
    record["trust"] = r.trust
    record["revised"] = r.revised
    if r.revised:
        ov = r.original_verification
        record["original_answer"] = r.original_answer
        record["original_fact_check"] = {"claims": [
            {"claim": c.claim, "verdict": c.verdict, "reason": c.reason} for c in ov.claims]}
    record["score"] = grade(q, r.answer, client=judge_client, judge_model=judge_model)
    return record


def summarize(folder: Path) -> dict:
    rows = [json.loads(line) for line in (folder / "results.jsonl").read_text(
        encoding="utf-8").splitlines() if line]
    by_cat = defaultdict(list)
    for row in rows:
        by_cat[row["category"]].append(row)

    def stats(group):
        ok = [r for r in group if "answer" in r]
        rates = [r["fact_check"]["support_rate"] for r in ok
                 if r.get("fact_check") and r["fact_check"]["support_rate"] is not None]
        with_claims = [r for r in ok if r.get("fact_check") and r["fact_check"]["claims"]]
        return {
            "n": len(group),
            "accuracy": round(sum(r["score"].get("correct", False) for r in group) / len(group), 3),
            "mean_recall": round(statistics.mean(r["score"].get("recall", float(r["score"].get(
                "correct", False))) for r in group), 3),
            "claim_support": round(statistics.mean(rates), 3) if rates else None,
            "answers_with_unsupported_claim": round(sum(
                any(c["verdict"] != "supported" for c in r["fact_check"]["claims"])
                for r in with_claims) / len(with_claims), 3) if with_claims else None,
            "median_seconds": round(statistics.median(r["seconds"] for r in ok), 1) if ok else None,
            "errors": len(group) - len(ok),
        }

    from .scoring import GROUPS, group_of
    by_group = defaultdict(list)
    for r in rows:
        by_group[group_of(r["category"])].append(r)
    summary = {
        "folder": folder.name,
        "model": rows[0]["model"] if rows else None,
        "overall": stats(rows) if rows else {},
        "by_group": {g: stats(by_group[g]) for g, _ in GROUPS if by_group[g]},
        "by_category": {c: stats(g) for c, g in sorted(by_cat.items())},
        "tokens_in_mean": round(statistics.mean(r["tokens"]["in"] for r in rows if "tokens" in r)),
        "tokens_out_mean": round(statistics.mean(r["tokens"]["out"] for r in rows if "tokens" in r)),
    }
    (folder / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    def pct(x):
        return "-" if x is None else f"{100 * x:.0f}%"

    lines = [f"# Benchmark results: {summary['model']} ({folder.name})", "",
             "| Category | n | Accuracy | Recall | Claims supported | Answers w/ unsupported claim | Median s |",
             "|---|---|---|---|---|---|---|"]
    titles = dict(GROUPS)
    for name, s in ([("**Overall**", summary["overall"])]
                    + [(f"*{titles[g]}*", s) for g, s in summary["by_group"].items()]
                    + list(summary["by_category"].items())):
        if s:
            lines.append(f"| {name} | {s['n']} | {pct(s['accuracy'])} | {pct(s['mean_recall'])} | "
                         f"{pct(s['claim_support'])} | {pct(s['answers_with_unsupported_claim'])} | "
                         f"{s['median_seconds']} |")
    (folder / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n" + "\n".join(lines))
    return summary


def rescore(folder: Path, regrade_behavior: bool = False) -> None:
    questions = {q["id"]: q for q in load_questions("all")}
    path = folder / "results.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    client = grader = None
    if regrade_behavior:
        from openai import OpenAI
        s = settings()
        client = OpenAI(base_url=s.llm_base_url, api_key=s.llm_api_key, timeout=600)
        cfg = json.loads((folder / "config.json").read_text(encoding="utf-8"))
        grader = panel_for(cfg.get("model"))
        cfg["behavior_grader"] = grader
        (folder / "config.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    changed = 0
    for r in rows:
        q = questions.get(r["id"])
        kinds = ("items", "strengths", "behavior") if regrade_behavior else ("items", "strengths")
        if q and "answer" in r and q["grading"] in kinds:
            new = grade(q, r["answer"], client=client, judge_model=grader)
            if new.get("correct") != r["score"].get("correct"):
                changed += 1
                print(f"  {r['id']}: {r['score'].get('correct')} -> {new['correct']}")
            r["score"] = new
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                    encoding="utf-8")
    print(f"Re-graded {folder.name}: {changed} verdict(s) changed")
    summarize(folder)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="dev", choices=["dev", "test", "all"])
    ap.add_argument("--model")
    ap.add_argument("--judge", help="fact-check model (default: the app's fast judge)")
    ap.add_argument("--grader", help="comma-separated grader models for behavior questions "
                                     "(default: a panel of three, never the tested model)")
    ap.add_argument("--workers", type=int, default=4, help="questions answered in parallel")
    ap.add_argument("--limit", type=int, help="only the first N questions (for a quick try)")
    ap.add_argument("--only", help="only categories whose name starts with this, e.g. hard_")
    ap.add_argument("--resume", help="results folder to continue")
    ap.add_argument("--summarize", help="only re-print the summary of a results folder")
    ap.add_argument("--rescore", help="re-grade saved answers in a results folder with the "
                                      "current grading rules (no new model calls for fact "
                                      "questions; behavior grades are kept)")
    ap.add_argument("--regrade-behavior", action="store_true",
                    help="with --rescore: also re-grade behavior questions (calls the grader)")
    args = ap.parse_args()

    if args.summarize:
        summarize(Path(args.summarize))
        return
    if args.rescore:
        rescore(Path(args.rescore), regrade_behavior=args.regrade_behavior)
        return

    if args.resume:
        # A resumed run must keep its original settings (split, model, fact-checker,
        # graders), whatever the defaults are; otherwise it would mix in other questions.
        cfg_path = Path(args.resume).resolve() / "config.json"
        if cfg_path.exists():
            old = json.loads(cfg_path.read_text(encoding="utf-8"))
            args.split = old.get("split", args.split)
            args.model = old.get("model", args.model)
            args.judge = old.get("fact_check_judge", args.judge)
            if old.get("behavior_grader") and not args.grader:
                args.grader = ",".join(old["behavior_grader"])
            print(f"Resuming with the run's own settings: split={args.split}, model={args.model}")

    agent = TrustMedAgent(model=args.model, judge_model=args.judge)
    judge_client = agent.checker.client
    # behavior questions are graded by a panel that never includes the tested model
    judge_model = ([m for m in args.grader.split(",") if m != agent.model] if args.grader
                   else panel_for(agent.model))
    questions = load_questions(args.split)
    if args.only:
        questions = [q for q in questions if q["category"].startswith(args.only)]
    questions = questions[: args.limit]

    if args.resume:
        folder = Path(args.resume).resolve()   # relative paths like eval\results\... work too
    else:
        stamp = datetime.now().strftime("%Y%m%d-%H%M")
        tag = f"-{args.only.rstrip('_')}" if args.only else ""
        folder = RESULTS / f"{agent.model}-{args.split}{tag}-{stamp}"
    folder.mkdir(parents=True, exist_ok=True)
    out_path = folder / "results.jsonl"
    done = set()
    if out_path.exists():
        done = {json.loads(line)["id"] for line in out_path.read_text(
            encoding="utf-8").splitlines() if line}
    todo = [q for q in questions if q["id"] not in done]
    (folder / "config.json").write_text(json.dumps({
        "model": agent.model, "fact_check_judge": agent.checker.model,
        "behavior_grader": judge_model, "split": args.split,
        "benchmark": BENCHMARK.name, "llm_base_url": settings().llm_base_url,
        "graph": agent.graph.info()}, indent=2), encoding="utf-8")

    print(f"Model {agent.model} | fact-check {agent.checker.model} | grader {judge_model} | "
          f"{len(todo)} questions to run "
          f"({len(done)} already done) | results in {folder.relative_to(ROOT)}")
    lock = threading.Lock()
    start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=args.workers) as pool, \
            open(out_path, "a", encoding="utf-8") as fh:
        futures = {pool.submit(run_one, agent, q, judge_client, judge_model): q for q in todo}
        for k, fut in enumerate(as_completed(futures), 1):
            q = futures[fut]
            try:
                rec = fut.result()
            except Exception as e:  # noqa: BLE001
                rec = {"id": q["id"], "category": q["category"], "question": q["question"],
                       "model": agent.model, "error": repr(e), "score": {"correct": False}}
            with lock:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                fh.flush()
            mark = "ERROR" if "answer" not in rec else ("ok " if rec["score"].get("correct")
                                                        else "WRONG")
            print(f"[{k}/{len(todo)}] {mark} {q['id']:<30} {rec.get('seconds', '-')}s")
    print(f"\nFinished in {(time.perf_counter() - start) / 60:.1f} min")
    summarize(folder)


if __name__ == "__main__":
    main()
