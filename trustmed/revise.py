"""
"Check, then fix": when the fact-checker flags claims in an answer, ask the
answering model to rewrite the answer without them (or to correct them when the
evidence clearly gives the right value). The rewritten answer is then
fact-checked again by the caller.

The model is told to change as little as possible: keep every other sentence
and every [rx:...] citation, and add nothing new.
"""
from __future__ import annotations

import json
import re
from typing import Any

MAX_EVIDENCE_CHARS = 40000

REVISE_PROMPT = """You are editing an answer written by a drug-information assistant. An \
independent fact-checker compared it with the database results (EVIDENCE) and found some \
statements that the evidence does not support.

Rewrite the answer so that:
1. Each flagged statement is removed. If the EVIDENCE clearly gives the correct value \
(for example a different count or strength), you may correct the statement instead.
2. Every other sentence, list item, number and [rx:...] citation stays exactly as written.
3. Nothing new is added: no new facts, no explanations of the edit, no apologies.
4. If a removal leaves a sentence or list broken, repair the wording minimally.

Return ONLY the revised answer text."""


def revise_answer(client: Any, model: str, question: str, answer: str,
                  flagged: list[dict[str, str]], evidence: list[dict[str, Any]],
                  reasoning_effort: str | None = None) -> str | None:
    """Return the revised answer, or None if the revision failed or came back empty."""
    ev = json.dumps(evidence, ensure_ascii=False)
    if len(ev) > MAX_EVIDENCE_CHARS:
        ev = ev[:MAX_EVIDENCE_CHARS] + " ... [truncated]"
    flagged_text = "\n".join(f"- {c['claim']}  (why: {c.get('reason', '')})" for c in flagged)
    messages = [
        {"role": "system", "content": REVISE_PROMPT},
        {"role": "user", "content": f"QUESTION:\n{question}\n\nANSWER:\n{answer}\n\n"
                                    f"FLAGGED STATEMENTS:\n{flagged_text}\n\nEVIDENCE:\n{ev}"},
    ]
    kwargs: dict[str, Any] = {"model": model, "messages": messages, "temperature": 0}
    if reasoning_effort:
        kwargs["reasoning_effort"] = reasoning_effort
    try:
        resp = client.chat.completions.create(**kwargs)
        text = resp.choices[0].message.content or ""
    except Exception:  # noqa: BLE001  keep the original answer if anything goes wrong
        return None
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    return text or None
