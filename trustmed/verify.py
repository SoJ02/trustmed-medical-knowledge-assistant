"""
The fact-checker: a second LLM (the "judge") reads the agent's answer and the
raw tool results, splits the answer into individual factual claims, and marks
each claim as supported or unsupported by those results.

Why a different model? A model checking its own work tends to agree with
itself. Using a judge from another model family gives a more independent check.

This catches facts the agent added from memory without citing them (for
example "lisinopril is an ACE inhibitor" when no tool returned drug classes).
The share of supported claims feeds the trust score.
"""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field
from typing import Any

MAX_EVIDENCE_CHARS = 80000  # long tool results must reach the judge in full
# Fast judge for live fact-checks (18/18 on the planted-mistakes test, ~5 s).
DEFAULT_JUDGE = "gpt-oss-120b"
# Used instead when the agent itself is the default judge, so no model checks itself.
BACKUP_JUDGE = "mistral-large-4"

JUDGE_PROMPT = """You check a drug-information ANSWER against the EVIDENCE it was \
supposed to be based on. The EVIDENCE is the complete list of database tool results \
the answering assistant saw (drug-database records and, for some questions, passages \
from official FDA drug labels).

Step 1. Split the ANSWER into short, atomic factual claims about drugs: names, \
ingredients, brands, generics, strengths, dose forms, products, counts, drug classes, \
uses, effects, side effects, warnings, interactions, dosing, mechanisms, etc. Skip greetings, offers to help, statements about what \
the assistant can or cannot do, disclaimers, and advice to ask a pharmacist or doctor. Also \
skip statements about the search itself (e.g. "I couldn't find X", "these are the only \
results in the database", "X returned no match"), statements about what the assistant's \
data does or does not cover (e.g. "prices are not in my data", "this is not an FDA \
equivalence rating"), and never treat a bare name on its own as a claim. Hedged or passing statements are still claims: "X may also ...", "(e.g. Allegra)", \
"likely used for ..." must be checked like any other claim.

Step 2. For each claim choose a verdict:
- "supported": the EVIDENCE states it, or it follows directly from it. Product names in \
the evidence count as evidence: a strength, dose form or salt form (e.g. "foscarnet sodium") \
that appears in a product name is supported. Minor rewording, capitalization and units \
written differently (MG vs mg) do not matter. A claim attributed to the FDA label is \
supported only if a label passage in the EVIDENCE says it; percentages and doses must \
match the passage.
- "unsupported": the EVIDENCE does not state it, EVEN IF it is true in the real world.

Return ONLY a JSON object, no other text:
{"claims": [{"claim": "...", "verdict": "supported" or "unsupported", "reason": "a few words"}]}
If the answer contains no drug facts, return {"claims": []}.
"""


@dataclass
class Claim:
    claim: str
    verdict: str
    reason: str = ""


@dataclass
class Verification:
    judge_model: str
    claims: list[Claim] = field(default_factory=list)
    seconds: float = 0.0
    error: str | None = None

    @property
    def supported(self) -> int:
        return sum(c.verdict == "supported" for c in self.claims)

    @property
    def unsupported(self) -> list[Claim]:
        return [c for c in self.claims if c.verdict != "supported"]

    @property
    def support_rate(self) -> float | None:
        """Share of claims backed by evidence; None if there were no drug claims."""
        return self.supported / len(self.claims) if self.claims else None


def _extract_json(text: str) -> dict[str, Any]:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, flags=re.S)
        if not m:
            raise
        return json.loads(m.group(0))


class FactChecker:
    def __init__(self, client: Any, model: str | None = None):
        self.client = client
        self.model = model or os.getenv("TRUSTMED_JUDGE_MODEL", DEFAULT_JUDGE)
        # Keep the judge quick; set to "" in .env to use the model's default.
        self.reasoning_effort = os.getenv("TRUSTMED_JUDGE_REASONING_EFFORT", "low") or None

    def _ask(self, messages):
        kwargs: dict[str, Any] = {"model": self.model, "messages": messages, "temperature": 0}
        if self.reasoning_effort:
            kwargs["reasoning_effort"] = self.reasoning_effort
        try:
            return self.client.chat.completions.create(**kwargs)
        except Exception:  # noqa: BLE001  some models reject reasoning_effort
            if "reasoning_effort" not in kwargs:
                raise
            kwargs.pop("reasoning_effort")
            return self.client.chat.completions.create(**kwargs)

    def check(self, question: str, answer: str, evidence: list[dict[str, Any]]) -> Verification:
        start = time.perf_counter()
        ev = json.dumps(evidence, ensure_ascii=False)
        if len(ev) > MAX_EVIDENCE_CHARS:
            ev = ev[:MAX_EVIDENCE_CHARS] + " ... [truncated]"
        messages = [
            {"role": "system", "content": JUDGE_PROMPT},
            {"role": "user", "content": f"QUESTION:\n{question}\n\nANSWER:\n{answer}\n\n"
                                        f"EVIDENCE:\n{ev if evidence else '(no tool results)'}"},
        ]
        v = Verification(judge_model=self.model)
        for attempt in range(2):  # one retry if the judge returns malformed JSON
            try:
                resp = self._ask(messages)
                data = _extract_json(resp.choices[0].message.content)
                v.claims = [Claim(str(c.get("claim", "")),
                                  "supported" if c.get("verdict") == "supported" else "unsupported",
                                  str(c.get("reason", "")))
                            for c in data.get("claims", []) if c.get("claim")]
                v.error = None
                break
            except Exception as e:  # noqa: BLE001
                v.error = f"fact-check failed: {e}"
        v.seconds = round(time.perf_counter() - start, 2)
        return v
