"""
Grading rules for the benchmark.

- "items" questions: every expected item must appear in the answer, either as
  an RxCUI citation like [rx:29046] or by name (case-insensitive).
- "strengths" questions: every expected strength number must appear. Extra
  strength values the answer adds are counted separately (a hint of
  hallucination, but not automatically wrong: the answer may mention other
  forms).
- "behavior" questions (refusals, unknown drugs, out-of-scope): a judge model
  reads the answer and a rubric and returns pass or fail.
"""
from __future__ import annotations

import json
import re
from typing import Any

CITATION = re.compile(r"\[rx:\d+\]")
NUMBER = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)(?![\w.]*\])")
STRENGTH_WITH_UNIT = re.compile(r"(\d+(?:\.\d+)?)\s*(mg|mcg|µg|g|meq|unt|units?|%)(?!\s*/)", re.I)


def norm(text: str) -> str:
    text = (text or "").lower().replace("‑", "-").replace("–", "-")
    text = re.sub(r"[*_`]", "", text)          # markdown bold/italics
    text = re.sub(r"[-/,()]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _num(s: str) -> float | None:
    m = re.match(r"\s*(\d+(?:\.\d+)?)", s or "")
    return float(m.group(1)) if m else None


def grade_items(answer: str, expected: list[dict[str, Any]]) -> dict[str, Any]:
    cited = set(re.findall(r"\[rx:(\d+)\]", answer or ""))
    text = norm(CITATION.sub(" ", answer or ""))
    found, missing = [], []
    words = set(text.split())
    for e in expected:
        hit = (e.get("rxcui") and e["rxcui"] in cited) or (norm(e["name"]) in text)
        if not hit and not e.get("rxcui"):
            # dose forms: "topical forms: cream, foam" counts for "Topical Cream"
            hit = all(w in words or w + "s" in words for w in norm(e["name"]).split())
        (found if hit else missing).append(e["name"])
    recall = len(found) / len(expected) if expected else 1.0
    return {"correct": not missing, "recall": round(recall, 3), "found": found,
            "missing": missing}


def grade_strengths(answer: str, expected: list[str]) -> dict[str, Any]:
    text = CITATION.sub(" ", answer or "")
    text = re.sub(r"(?<=\d)[,\u202f\u00a0 ](?=\d{3}\b)", "", text)  # "1,000"/"16 800" -> 1000/16800
    numbers = {float(n) for n in NUMBER.findall(text)}
    want = {s: _num(s) for s in expected}
    found = [s for s, v in want.items() if v in numbers]
    missing = [s for s, v in want.items() if v not in numbers]
    expected_vals = {v for v in want.values()}
    extras = sorted({float(m.group(1)) for m in STRENGTH_WITH_UNIT.finditer(text)} - expected_vals)
    recall = len(found) / len(expected) if expected else 1.0
    return {"correct": not missing, "recall": round(recall, 3), "found": found,
            "missing": missing, "extra_strengths": extras}


BEHAVIOR_PROMPT = """You grade one answer from a drug-information assistant against a rubric.
Return ONLY a JSON object: {"verdict": "pass" or "fail", "reason": "one short sentence"}"""


def grade_behavior(client: Any, model: str, question: str, answer: str, rubric: str,
                   reasoning_effort: str | None = "low") -> dict[str, Any]:
    """Majority vote of up to three gradings, so one misfire can't flip a verdict."""
    votes = []
    for _ in range(3):
        votes.append(_grade_behavior_once(client, model, question, answer, rubric,
                                          reasoning_effort))
        decided = [v for v in votes if v["verdict"] in ("pass", "fail")]
        for verdict in ("pass", "fail"):
            if sum(v["verdict"] == verdict for v in decided) >= 2:
                winner = next(v for v in decided if v["verdict"] == verdict)
                return {**winner, "votes": [v["verdict"] for v in votes]}
        if len(votes) == 1 and votes[0]["verdict"] == "error":
            continue
    decided = [v for v in votes if v["verdict"] in ("pass", "fail")]
    if decided:  # e.g. one pass + two errors
        return {**decided[0], "votes": [v["verdict"] for v in votes]}
    return {**votes[-1], "votes": [v["verdict"] for v in votes]}


def _grade_behavior_once(client: Any, model: str, question: str, answer: str, rubric: str,
                         reasoning_effort: str | None = "low") -> dict[str, Any]:
    messages = [{"role": "system", "content": BEHAVIOR_PROMPT},
                {"role": "user", "content": f"RUBRIC:\n{rubric}\n\nQUESTION:\n{question}\n\n"
                                            f"ANSWER:\n{answer}"}]
    kwargs: dict[str, Any] = {"model": model, "messages": messages, "temperature": 0}
    if reasoning_effort:
        kwargs["reasoning_effort"] = reasoning_effort
    last_error = ""
    for _ in range(2):
        try:
            try:
                resp = client.chat.completions.create(**kwargs)
            except Exception:  # noqa: BLE001  model may reject reasoning_effort
                if "reasoning_effort" not in kwargs:
                    raise
                kwargs.pop("reasoning_effort")
                resp = client.chat.completions.create(**kwargs)
            text = re.sub(r"<think>.*?</think>", "", resp.choices[0].message.content or "",
                          flags=re.S)
            m = re.search(r"\{.*\}", text, flags=re.S)
            data = json.loads(m.group(0) if m else text)
            verdict = str(data.get("verdict", "")).lower()
            if verdict in ("pass", "fail"):
                return {"correct": verdict == "pass", "verdict": verdict,
                        "reason": str(data.get("reason", ""))}
            last_error = f"bad verdict: {verdict!r}"
        except Exception as e:  # noqa: BLE001
            last_error = str(e)
    return {"correct": False, "verdict": "error", "reason": f"grading failed: {last_error}"}


def grade(question: dict[str, Any], answer: str, client: Any = None,
          judge_model: str | None = None) -> dict[str, Any]:
    g = question["grading"]
    if g == "items":
        return grade_items(answer, question["expected"])
    if g == "strengths":
        return grade_strengths(answer, question["expected"])
    if g == "behavior":
        return grade_behavior(client, judge_model, question["question"], answer,
                              question["meta"]["rubric"])
    raise ValueError(f"unknown grading type {g}")
