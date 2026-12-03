"""
Learn and evaluate the trust score.

Label for each benchmark answer: trustworthy = graded correct AND the neutral
judge found no unsupported claim. Clues come from what the live system knows
(trustmed/trust.py). We then check whether the score is *calibrated*: of the
answers scored ~90, are ~90% actually trustworthy?

Usage (from the repo root):
    python -m eval.fit_trust                 # fit on the bake-off dev runs, save weights
    python -m eval.fit_trust --evaluate eval/results/<test-run>   # check saved weights on new data
"""
from __future__ import annotations

import argparse
import json
import math
import random
from pathlib import Path

from trustmed.trust import FEATURES, WEIGHTS_FILE, TrustScorer, features_from_record

from .bakeoff import DEFAULT_MODELS, latest_run

ROOT = Path(__file__).resolve().parent.parent
LABEL_JUDGE = "deepseek-v4-1-flash"


def load(folder: Path, judge: str = LABEL_JUDGE):
    rows = [json.loads(x) for x in (folder / "results.jsonl").read_text(encoding="utf-8").splitlines() if x]
    rj_path = folder / f"rejudge_{judge}.jsonl"
    if not rj_path.exists():
        raise SystemExit(f"{folder.name}: no {rj_path.name}. Run: python -m eval.rejudge "
                         f"--judge {judge} {folder}")
    rj = {d["id"]: d for d in (json.loads(x) for x in rj_path.read_text(encoding="utf-8").splitlines() if x)}
    data = []
    for r in rows:
        if "answer" not in r or r["id"] not in rj:
            continue
        clean = not any(c["verdict"] != "supported" for c in rj[r["id"]]["claims"])
        y = int(bool(r["score"].get("correct")) and clean)
        data.append({"model": r["model"], "id": r["id"], "x": features_from_record(r), "y": y})
    return data


def fit(data, l2=0.05, steps=4000, lr=0.5):
    """Plain logistic regression with gradient descent (no extra packages needed)."""
    w = {k: 0.0 for k in FEATURES}
    b = 0.0
    n = len(data)
    pos = sum(d["y"] for d in data)
    # balance the classes so rare "untrustworthy" answers still matter
    cw = {1: n / (2 * max(pos, 1)), 0: n / (2 * max(n - pos, 1))}
    for _ in range(steps):
        gw = {k: 0.0 for k in FEATURES}
        gb = 0.0
        for d in data:
            z = b + sum(w[k] * d["x"][k] for k in FEATURES)
            p = 1 / (1 + math.exp(-z))
            err = (p - d["y"]) * cw[d["y"]]
            gb += err
            for k in FEATURES:
                gw[k] += err * d["x"][k]
        b -= lr * gb / n
        for k in FEATURES:
            w[k] -= lr * (gw[k] / n + l2 * w[k])
    return b, w


def calibrate(data, b, w):
    """Platt scaling: fit a 1-D logistic on the raw score so probabilities match reality
    (class balancing during training pushes raw scores too low)."""
    zs = [(b + sum(w[k] * d["x"][k] for k in FEATURES), d["y"]) for d in data]
    a, c = 1.0, 0.0
    for _ in range(4000):
        ga = gc = 0.0
        for z, y in zs:
            p = 1 / (1 + math.exp(-(a * z + c)))
            ga += (p - y) * z
            gc += (p - y)
        a -= 0.1 * ga / len(zs)
        c -= 0.1 * gc / len(zs)
    return b * a + c, {k: v * a for k, v in w.items()}


def predict(d, b, w):
    return 1 / (1 + math.exp(-(b + sum(w[k] * d["x"][k] for k in FEATURES))))


def auroc(scores, ys):
    """Chance that a random trustworthy answer scores higher than a random untrustworthy one."""
    pos = [s for s, y in zip(scores, ys) if y]
    neg = [s for s, y in zip(scores, ys) if not y]
    if not pos or not neg:
        return float("nan")
    wins = sum((p > q) + 0.5 * (p == q) for p in pos for q in neg)
    return wins / (len(pos) * len(neg))


def brier(scores, ys):
    return sum((s - y) ** 2 for s, y in zip(scores, ys)) / len(ys)


def reliability(scores, ys, edges=(0, .5, .8, .9, .95, 1.0001)):
    rows = []
    for lo, hi in zip(edges, edges[1:]):
        idx = [i for i, s in enumerate(scores) if lo <= s < hi]
        if idx:
            rows.append((lo, min(hi, 1), len(idx), sum(scores[i] for i in idx) / len(idx),
                         sum(ys[i] for i in idx) / len(idx)))
    ece = sum(n * abs(mean_s - frac) for *_, n, mean_s, frac in
              [(None, None, r[2], r[3], r[4]) for r in rows]) / len(scores)
    return rows, ece


def report(title, scores, ys):
    rows, ece = reliability(scores, ys)
    lines = [f"### {title}", "",
             f"- Answers: {len(ys)} ({sum(ys)} trustworthy, {len(ys) - sum(ys)} not)",
             f"- **AUROC** (does the score rank good answers above bad ones? 0.5 = coin flip, 1.0 = perfect): **{auroc(scores, ys):.2f}**",
             f"- **Calibration error** (average gap between the score and reality; lower is better): **{ece:.3f}**",
             f"- Brier score (lower is better): {brier(scores, ys):.3f}", "",
             "| Trust score range | Answers | Average score | Actually trustworthy |", "|---|---|---|---|"]
    for lo, hi, n, mean_s, frac in rows:
        lines.append(f"| {100 * lo:.0f}–{100 * hi:.0f} | {n} | {100 * mean_s:.0f} | {100 * frac:.0f}% |")
    return lines + [""]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--evaluate", help="evaluate the saved weights on another results folder")
    ap.add_argument("--evaluate-latest", metavar="MODEL",
                    help="evaluate on the latest TEST-split run of this model")
    args = ap.parse_args()

    if args.evaluate_latest:
        run = latest_run(args.evaluate_latest, "test")
        if not run:
            raise SystemExit(f"No test run found for {args.evaluate_latest}")
        args.evaluate = str(run)
    if args.evaluate:
        data = load(Path(args.evaluate))
        scorer = TrustScorer()
        scores = [scorer.probability(d["x"]) for d in data]
        lines = report(f"Held-out evaluation: {Path(args.evaluate).name}", scores, [d["y"] for d in data])
        out = Path(args.evaluate) / "trust_evaluation.md"
        out.write_text("\n".join(lines), encoding="utf-8")
        print("\n".join(lines) + f"\nSaved to {out}")
        return

    folders = [r for m in DEFAULT_MODELS if (r := latest_run(m, "dev"))]
    data = [d for f in folders for d in load(f)]
    models = sorted({d["model"] for d in data})
    print(f"{len(data)} answers from {len(models)} models; "
          f"{sum(d['y'] for d in data)} trustworthy, {len(data) - sum(d['y'] for d in data)} not")

    # Leave-one-model-out: train on 5 models, score the 6th, repeat.
    cv_scores, cv_y, base = [], [], {"Citations verified only": [], "Fact-check share only": [],
                                      "Old-style fixed score": []}
    for held in models:
        train = [d for d in data if d["model"] != held]
        test = [d for d in data if d["model"] == held]
        b, w = calibrate(train, *fit(train))
        for d in test:
            cv_scores.append(predict(d, b, w))
            cv_y.append(d["y"])
            base["Citations verified only"].append(d["x"]["citations_ok"])
            base["Fact-check share only"].append(d["x"]["claim_support"])
            base["Old-style fixed score"].append(0.89)  # old TrustMed gave ~89 almost always

    b, w = calibrate(data, *fit(data))
    WEIGHTS_FILE.write_text(json.dumps({
        "intercept": round(b, 4), "weights": {k: round(v, 4) for k, v in w.items()},
        "trained_on": [f.name for f in folders], "label_judge": LABEL_JUDGE,
        "label": "graded correct AND no unsupported claim per the neutral judge"}, indent=2),
        encoding="utf-8")

    lines = ["# Trust score: how well does it work?", "",
             "Label: an answer is *trustworthy* if it was graded correct **and** the neutral "
             f"judge (`{LABEL_JUDGE}`) found no unsupported claim in it.", "",
             "## Learned weights (positive = raises trust)", "",
             "| Clue | Weight |", "|---|---|", f"| (intercept) | {b:+.2f} |"]
    lines += [f"| {k} | {v:+.2f} |" for k, v in w.items()]
    lines += ["", "## Leave-one-model-out evaluation (trained on 5 models, tested on the 6th)", ""]
    lines += report("Trust score (logistic regression on all clues)", cv_scores, cv_y)
    lines += ["### Baselines (AUROC)", ""]
    for name, s in base.items():
        a = auroc(s, cv_y)
        lines.append(f"- {name}: {'n/a (same score for every answer)' if math.isnan(a) else f'{a:.2f}'}")
    out = ROOT / "eval" / "results" / "trust-report.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines) + f"\n\nWeights saved to {WEIGHTS_FILE.relative_to(ROOT)}; report: {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
