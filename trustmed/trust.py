"""
The trust score: one number (0-100) that says how likely an answer is to be
fully correct with nothing made up.

It combines a few "clues" that are available for every live answer:
  - claim_support      share of the answer's claims the fact-checker could back
  - unsupported_claims how many claims it could NOT back (capped at 3, scaled 0-1)
  - entity_confidence  how confidently the drug name(s) were matched
                       (1.0 exact name, ~0.8 typo-corrected, lower = shakier)
  - citations_ok       1 if the answer cites sources (RxCUIs or FDA labels) and every one is real
  - tool_error         1 if any lookup failed
  - no_drug_claims     1 if the answer contains no drug facts (e.g. a refusal)
  - background_cues    words that signal facts from the model's memory rather than the
                       graph ("used to treat", "antifungal", "commonly", "e.g." ...), 0-1
  - answer_length      longer answers have more room for extras (characters / 1500, max 1)

The clues are combined with logistic regression, a simple model that turns a
weighted sum into a probability. The weights are learned from benchmark answers
(eval/fit_trust.py) and stored in trust_weights.json next to this file.
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

FEATURES = ["claim_support", "unsupported_claims", "entity_confidence", "citations_ok",
            "tool_error", "no_drug_claims", "background_cues", "answer_length"]
# Phrases that usually introduce knowledge the graph does not contain
BACKGROUND_CUES = re.compile(
    r"\b(used (?:to|for)|treats?|treatment of|indicated|class|antifungal|antibiotic|"
    r"antiseptic|inhibitor|blocker|agonist|antagonist|steroid|corticosteroid|supplement|"
    r"typically|commonly|usually|often|known as|such as|e\.g\.)\b", re.I)
WEIGHTS_FILE = Path(__file__).with_name("trust_weights.json")

# Used only until eval/fit_trust.py has produced trust_weights.json
DEFAULT_WEIGHTS = {"intercept": -3.0, "weights": {
    "claim_support": 4.0, "unsupported_claims": -3.0, "entity_confidence": 2.0,
    "citations_ok": 1.0, "tool_error": -1.0, "no_drug_claims": 2.5,
    "background_cues": -2.0, "answer_length": -1.0}}


# Sentences that disclaim knowledge ("... is not in my data") may mention "treats" etc.
# without asserting anything, so they don't count as background-knowledge cues.
DISCLAIMER = re.compile(r"not in my data|isn't in my data|not (?:included|covered|available)|"
                        r"(?:don't|do not|can't|cannot) (?:have|provide|tell|advise|determine)|"
                        r"ask (?:a|your) (?:pharmacist|doctor)|beyond (?:my|the) data", re.I)


def count_background_cues(answer: str, evidence_text: str = "") -> int:
    """Cue words in non-disclaimer sentences that the tool results do NOT contain.
    (Once a tool returns drug classes or uses, words like "inhibitor" or "treat" are
    sourced facts, not background knowledge.)"""
    evidence_text = evidence_text.lower()
    sentences = re.split(r"(?<=[.!?])\s+|\n+", answer)
    return sum(1 for s in sentences if not DISCLAIMER.search(s)
               for m in BACKGROUND_CUES.finditer(s)
               if m.group(0).lower() not in evidence_text)


def _evidence_text(rec: dict[str, Any]) -> str:
    return " ".join(json.dumps(t.get("result", {}), ensure_ascii=False)
                    for t in rec.get("tool_calls") or [])


def features_from_record(rec: dict[str, Any]) -> dict[str, float]:
    """Clues from a saved benchmark record or from a live answer (same shape)."""
    fc = rec.get("fact_check") or {}
    claims = fc.get("claims") or []
    n_unsup = sum(c["verdict"] != "supported" for c in claims)
    support = (len(claims) - n_unsup) / len(claims) if claims else 1.0
    tops = [r["top"]["confidence"] for r in rec.get("resolves", []) if r.get("top")]
    cited = (rec.get("cited_rxcuis") or []) + (rec.get("cited_labels") or [])
    return {
        "claim_support": support,
        "unsupported_claims": min(n_unsup, 3) / 3,
        "entity_confidence": min(tops) if tops else 1.0,
        "citations_ok": float(bool(cited) and not rec.get("unsupported_citations")),
        "tool_error": float((rec.get("tool_errors") or 0) > 0),
        "no_drug_claims": float(not claims),
        "background_cues": min(count_background_cues(rec.get("answer") or "",
                                                      _evidence_text(rec)), 3) / 3,
        "answer_length": min(len(rec.get("answer") or "") / 1500, 1.0),
    }


def record_from_result(result: Any) -> dict[str, Any]:
    """Turn a live AgentResult into the same shape as a saved benchmark record."""
    v = result.verification
    return {
        "answer": result.answer,
        "fact_check": None if v is None else {
            "claims": [{"claim": c.claim, "verdict": c.verdict} for c in v.claims]},
        "resolves": [{"top": (c.result.get("candidates") or [None])[0]}
                     for c in result.tool_calls if c.name == "resolve_drug"],
        "cited_rxcuis": result.cited_rxcuis,
        "cited_labels": getattr(result, "cited_labels", []),
        "unsupported_citations": result.unsupported_citations,
        "tool_errors": sum(1 for c in result.tool_calls if c.result.get("ok") is False),
        "tool_calls": [{"name": c.name, "result": c.result} for c in result.tool_calls],
    }


def _label(score: int, no_claims: bool) -> str:
    if no_claims:
        return "No drug facts"
    return "High" if score >= 80 else "Medium" if score >= 50 else "Low"


class TrustScorer:
    def __init__(self, path: Path = WEIGHTS_FILE):
        cfg = json.loads(path.read_text(encoding="utf-8")) if path.exists() else DEFAULT_WEIGHTS
        self.intercept = cfg["intercept"]
        self.weights = cfg["weights"]
        self.fitted = path.exists()

    def probability(self, f: dict[str, float]) -> float:
        z = self.intercept + sum(self.weights[k] * f[k] for k in FEATURES)
        return 1 / (1 + math.exp(-z))

    def score(self, rec: dict[str, Any]) -> dict[str, Any]:
        f = features_from_record(rec)
        p = self.probability(f)
        s = round(100 * p)
        claims = (rec.get("fact_check") or {}).get("claims") or []
        n_unsup = sum(c["verdict"] != "supported" for c in claims)
        reasons = []
        if claims:
            reasons.append(f"{len(claims) - n_unsup}/{len(claims)} claims backed by the sources")
        if not rec.get("resolves"):
            pass  # no name lookup happened, so say nothing about name matching
        elif f["entity_confidence"] >= 0.99:
            reasons.append("drug name matched exactly")
        else:
            reasons.append(f"drug name matched approximately ({f['entity_confidence']:.0%})")
        if f["citations_ok"]:
            reasons.append("all citations verified")
        if f["tool_error"]:
            reasons.append("a lookup failed")
        if f["background_cues"] > 0:
            reasons.append("contains wording that often signals background knowledge")
        return {"score": s, "label": _label(s, not claims), "probability": round(p, 4),
                "reasons": reasons, "features": f}
