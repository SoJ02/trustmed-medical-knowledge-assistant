"""
Apples-to-apples comparison with the OLD TrustMed (Rasa + UMLS graph).

Runs the new agent on the old project's own 101 questions
(focused_dataset/qas.jsonl) and grades the answers with the old project's own
grading functions (focused_dataset/eval_runner.py, "strict" and "friendly"),
so the only thing that changes is the system being tested.

Usage (from the repo root, Neo4j running, venv active):
    python -m eval.run_legacy
    python -m eval.run_legacy --resume eval/results/legacy-<folder>
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import threading
import types
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

from trustmed.agent import TrustMedAgent

ROOT = Path(__file__).resolve().parent.parent
OLD_DIR = ROOT / "focused_dataset"
# The old system's published results (focused_dataset/eval_summary_*.txt)
OLD_RESULTS = {"strict": {"overall": 18 / 101, "brand_to_generic": 4 / 53,
                          "product_ingredients": 14 / 40, "products_by_ingredient": 0 / 8},
               "friendly": {"overall": 84 / 101, "brand_to_generic": 53 / 53,
                            "product_ingredients": 26 / 40, "products_by_ingredient": 5 / 8}}


def load_old_grader():
    """Import the old eval_runner.py for its grading functions only."""
    sys.modules.setdefault("requests", types.ModuleType("requests"))  # not used for grading
    spec = importlib.util.spec_from_file_location("old_eval_runner", OLD_DIR / "eval_runner.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def old_grade(g, q, text):
    intent = q["intent"]
    if intent == "brand_to_generic":
        return g.STRICT_brand_to_generic(text, q["answer"]), g.FRIENDLY_brand_to_generic(text, q["answer"])
    if intent == "product_ingredients":
        return (g.STRICT_product_ingredients(text, q["answer"]),
                g.FRIENDLY_product_ingredients(text, q["answer"]))
    if intent == "products_by_ingredient":
        exp = q.get("answer_products", [])
        return (g.STRICT_products_by_ingredient(text, exp),
                g.FRIENDLY_products_by_ingredient(text, exp, q.get("ingredient_name", "")))
    return False, False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--resume")
    args = ap.parse_args()

    grader = load_old_grader()
    qas = [json.loads(x) for x in (OLD_DIR / "qas.jsonl").read_text(encoding="utf-8").splitlines() if x]
    for k, q in enumerate(qas, 1):
        q["id"] = f"legacy-{k:03d}"
    agent = TrustMedAgent(model=args.model, verify=False)  # grading here is rule-based

    folder = Path(args.resume).resolve() if args.resume else (
        ROOT / "eval" / "results" / f"legacy-{agent.model}-{datetime.now():%Y%m%d-%H%M}")
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / "results.jsonl"
    done = {json.loads(x)["id"] for x in out.read_text(encoding="utf-8").splitlines() if x} \
        if out.exists() else set()
    todo = [q for q in qas if q["id"] not in done]
    print(f"Model {agent.model} | {len(todo)} old questions to run | results in "
          f"{folder.relative_to(ROOT)}")

    def run(q):
        # Is the thing being asked about still in today's RxNorm prescribable list?
        subject = q.get("brand_name") or q.get("product_name") or q.get("ingredient_name")
        found = agent.graph.resolve_drug(subject)
        in_graph = bool(found.get("ok")) and found["candidates"][0]["match"] in ("exact", "synonym")
        r = agent.ask(q["q"])
        strict, friendly = old_grade(grader, q, r.answer)
        return {"id": q["id"], "intent": q["intent"], "question": q["q"], "answer": r.answer,
                "strict": bool(strict), "friendly": bool(friendly),
                "subject_in_current_rxnorm": in_graph, "seconds": r.seconds,
                "tools": [c.name for c in r.tool_calls]}

    lock = threading.Lock()
    with ThreadPoolExecutor(max_workers=args.workers) as pool, open(out, "a", encoding="utf-8") as fh:
        futs = {pool.submit(run, q): q for q in todo}
        for k, f in enumerate(as_completed(futs), 1):
            q = futs[f]
            try:
                rec = f.result()
            except Exception as e:  # noqa: BLE001
                rec = {"id": q["id"], "intent": q["intent"], "question": q["q"], "error": repr(e),
                       "strict": False, "friendly": False, "subject_in_current_rxnorm": None}
            with lock:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                fh.flush()
            print(f"[{k}/{len(todo)}] strict={'ok ' if rec['strict'] else 'no '} "
                  f"friendly={'ok ' if rec['friendly'] else 'no '} {q['id']}  {rec.get('seconds', '-')}s")

    rows = [json.loads(x) for x in out.read_text(encoding="utf-8").splitlines() if x]
    groups = defaultdict(list)
    for r in rows:
        groups[r["intent"]].append(r)

    def rate(rs, key):
        return sum(r[key] for r in rs) / len(rs) if rs else 0.0

    lines = ["# Old vs new TrustMed on the old project's own 101 questions",
             "", "Graded by the old project's own grader (`focused_dataset/eval_runner.py`).", "",
             "| Question type | n | Old strict | **New strict** | Old friendly | **New friendly** |",
             "|---|---|---|---|---|---|"]
    for name, rs in [("Overall", rows)] + sorted(groups.items()):
        key = "overall" if name == "Overall" else name
        lines.append(f"| {name} | {len(rs)} | {OLD_RESULTS['strict'][key]:.0%} | "
                     f"**{rate(rs, 'strict'):.0%}** | {OLD_RESULTS['friendly'][key]:.0%} | "
                     f"**{rate(rs, 'friendly'):.0%}** |")
    current = [r for r in rows if r.get("subject_in_current_rxnorm")]
    lines += ["", f"Questions about drugs still in the current RxNorm prescribable list: "
                  f"{len(current)}/{len(rows)}. New system on those: strict "
                  f"{rate(current, 'strict'):.0%}, friendly {rate(current, 'friendly'):.0%}."]
    (folder / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n" + "\n".join(lines))


if __name__ == "__main__":
    main()
