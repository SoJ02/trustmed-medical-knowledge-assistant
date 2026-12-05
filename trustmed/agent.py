"""
The TrustMed agent: an LLM that answers drug questions by calling the
knowledge-graph tools in trustmed/graph.py.

How one question is answered:
  1. The question goes to the model together with a description of the tools.
  2. The model replies either with an answer, or with "please call tool X with
     these arguments" (a tool call).
  3. We run the tool against Neo4j and send the result back to the model.
  4. Repeat until the model gives a final answer (or a step limit is reached).
  5. We check the answer's citations: every [rx:...] it cites must be an RxCUI
     that actually appeared in a tool result. Anything else is flagged.

The model never sees the database directly; it can only learn facts through
the tools. That is what keeps answers grounded.
"""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field
from typing import Any

from .config import settings
from .graph import DrugGraph

MAX_STEPS = 8                 # tool-calling rounds before we force an answer
MAX_TOOL_RESULT_CHARS = 12000  # keep tool results from flooding the model
# Check-then-fix should remove a claim or two, not most of the answer. A rewrite that
# keeps less than half of a longer answer is rejected (seen in the benchmark: a model
# occasionally returned only the last sentence).
KEEP_SHARE = 0.5
MIN_GUARD_CHARS = 300
NO_LOOKUP_REMINDER = ("(System check) You answered without calling any tool. Every drug fact "
                      "must come from the tools: if the question involves a drug, look it up "
                      "now and answer from the results. If it needs no drug facts, repeat "
                      "your answer unchanged.")
CITATION_RE = re.compile(r"\[rx:(\d+)\]")
LABEL_CITATION_RE = re.compile(r"\[label:([0-9a-fA-F-]{8,})\]")

SYSTEM_PROMPT_TEMPLATE = """You are TrustMed, a drug-information assistant. You answer questions about \
US drugs using ONLY the data you can query through tools: a knowledge graph built from RxNorm \
(the US National Library of Medicine's drug vocabulary) and MED-RT (its drug-class and \
indication reference){label_intro}.

Rules:
1. Use the tools for every drug fact. Never answer from memory, even if you are confident.
   Start by calling resolve_drug on each drug name the user mentions to get its RxCUI.
   Do not add background facts the tools did not return (drug class, what it treats, how it
   works, common nicknames). An answer with fewer facts is better than one with unsupported ones.
2. If resolve_drug returns only fuzzy matches, or several plausible candidates, say which one \
you picked and why. If it is genuinely unclear, ask the user to clarify instead of guessing.
3. Cite every drug fact with the RxCUI it came from, written exactly like [rx:29046], right \
after the fact. Only cite RxCUIs that appeared in tool results.{label_citation_rule}
{scope_rule}5. Never give personal medical advice (whether someone should take, stop, switch or dose a \
drug). Give the factual information and suggest asking a pharmacist or doctor.
6. "Substitutes" from find_substitutes mean same RxNorm ingredients, strength and form. They are \
not an official FDA therapeutic-equivalence rating; say so when you list them.
7. Be concise. Use short lists for multiple items. If a tool result was truncated, say how many \
items exist in total.
"""

SCOPE_WITHOUT_LABELS = """4. The graph covers: names, brands vs generics, ingredients, strengths, dose forms, products, \
substitutes with the same ingredients, ingredient combinations, and (from MED-RT) drug classes, \
mechanisms of action, conditions a drug "may treat" or "may prevent", and conditions it is \
"contraindicated with". It does NOT cover side effects, drug-drug interactions, dosing \
instructions, prices or availability. If asked about those, say clearly that this information is \
not in your data yet; do not fill the gap from memory.
   When you use MED-RT facts, say they come from MED-RT, and present "may treat" as a reference \
link rather than an official or complete list of approved uses. Cite MED-RT facts with the \
ingredient's RxCUI. For drug classes, use get_drug_classes rather than your own knowledge.
"""

SCOPE_WITH_LABELS = """4. The graph covers: names, brands vs generics, ingredients, strengths, dose forms, products, \
substitutes with the same ingredients, ingredient combinations, and (from MED-RT) drug classes, \
mechanisms of action, conditions a drug "may treat" or "may prevent", and conditions it is \
"contraindicated with". For side effects, warnings, boxed warnings, drug interactions (including \
alcohol), pregnancy, overdose, approved uses and label dosing, call search_drug_label: it returns \
passages from the drug's official FDA label. Report only what those passages say, name the label \
(e.g. "According to the FDA label for Zestril"; if label_scope says it is another product's \
label, say so in plain words, e.g. "the FDA label for Norvasc, a brand of amlodipine"; do not \
mention RxCUIs or "representative label" in the text), and cite each label fact as [label:LABEL_ID] using \
the label_id from the tool result. If the passages don't answer the question, say so; do not fill \
gaps from memory. Prices and availability are not in your data.
   When you use MED-RT facts, say they come from MED-RT, and present "may treat" as a reference \
link rather than an official or complete list of approved uses. Cite MED-RT facts with the \
ingredient's RxCUI. For drug classes, use get_drug_classes rather than your own knowledge.
   Label dosing may be quoted as general label information ("the label lists 10 mg once daily as \
the usual starting dose for hypertension"), never turned into advice for this user. If the label \
has a boxed warning relevant to the question, mention it.
"""


LABEL_CITATION_RULE = """
   Exception: a fact taken from an FDA label passage (side effects, warnings, doses, \
interactions, uses...) is cited ONLY with that label, written \
[label:LABEL_ID] with the label_id from the tool result, on every such fact. Never put [rx:...] on a \
label fact: the RxCUI identifies the drug, it is not the source of the label text."""


def build_system_prompt(labels_available: bool) -> str:
    return (SYSTEM_PROMPT_TEMPLATE
            .replace("{scope_rule}", SCOPE_WITH_LABELS if labels_available else SCOPE_WITHOUT_LABELS)
            .replace("{label_intro}", ", plus official FDA drug labels" if labels_available else "")
            .replace("{label_citation_rule}", LABEL_CITATION_RULE if labels_available else ""))


SYSTEM_PROMPT = build_system_prompt(False)  # kept for reference/tests

LABEL_TOOL = {"type": "function", "function": {
    "name": "search_drug_label",
    "description": "Passages from the official FDA label of a drug: side effects, warnings, "
                   "boxed warnings, interactions (incl. alcohol), contraindications, pregnancy, "
                   "overdose, uses, and dosing. Give the RxCUI of an ingredient, brand or "
                   "product (from resolve_drug) and the user's question.",
    "parameters": {"type": "object", "properties": {
        "rxcui": {"type": "string"},
        "question": {"type": "string", "description": "What to look for, in plain words."},
        "sections": {"type": "array", "items": {"type": "string", "enum": [
            "boxed_warning", "indications_and_usage", "purpose", "dosage_and_administration",
            "dosage_forms_and_strengths", "contraindications", "do_not_use",
            "warnings_and_cautions", "warnings", "precautions", "ask_doctor",
            "ask_doctor_or_pharmacist", "when_using", "stop_use", "adverse_reactions",
            "drug_interactions", "use_in_specific_populations", "pregnancy",
            "pregnancy_or_breast_feeding", "lactation", "nursing_mothers", "pediatric_use",
            "geriatric_use", "overdosage", "mechanism_of_action"]},
            "description": "Optional: limit the search to these label sections."},
        "label_type": {"type": "string", "enum": ["prescription", "otc"],
                       "description": "Optional: prefer the prescription or OTC label."}},
        "required": ["rxcui", "question"]}}}

TOOLS: list[dict[str, Any]] = [
    {"type": "function", "function": {
        "name": "resolve_drug",
        "description": "Find the knowledge-graph concepts matching a drug name the user typed "
                       "(brand, generic, ingredient or product; typos allowed). Returns "
                       "candidates with RxCUI, type and a 0-1 match confidence. Call this first.",
        "parameters": {"type": "object", "properties": {
            "text": {"type": "string", "description": "The drug name as the user wrote it."}},
            "required": ["text"]}}},
    {"type": "function", "function": {
        "name": "get_drug_info",
        "description": "Everything known about one concept by RxCUI: for a brand, its "
                       "ingredients and products; for a product, its ingredients with "
                       "strengths, dose form, brand and generic version; for an ingredient, "
                       "its brands and product counts.",
        "parameters": {"type": "object", "properties": {
            "rxcui": {"type": "string"}}, "required": ["rxcui"]}}},
    {"type": "function", "function": {
        "name": "find_products",
        "description": "List products (generic and/or branded) that contain an ingredient.",
        "parameters": {"type": "object", "properties": {
            "ingredient_rxcui": {"type": "string"},
            "single_ingredient_only": {"type": "boolean",
                                       "description": "Exclude combination products."},
            "dose_form": {"type": "string",
                          "description": "Optional filter text, e.g. 'tablet', 'oral solution'."},
            "product_type": {"type": "string", "enum": ["all", "generic", "branded"]},
            "limit": {"type": "integer", "description": "Max products to return (default 25)."}},
            "required": ["ingredient_rxcui"]}}},
    {"type": "function", "function": {
        "name": "find_substitutes",
        "description": "Products interchangeable with a specific generic or branded product. "
                       "mode 'exact' = same ingredients, strengths and dose form; "
                       "'same_ingredients' = same ingredients, any strength or form.",
        "parameters": {"type": "object", "properties": {
            "drug_rxcui": {"type": "string"},
            "mode": {"type": "string", "enum": ["exact", "same_ingredients"]}},
            "required": ["drug_rxcui"]}}},
    {"type": "function", "function": {
        "name": "get_strengths",
        "description": "Strengths available for an ingredient's single-ingredient generic "
                       "products, grouped by dose form.",
        "parameters": {"type": "object", "properties": {
            "ingredient_rxcui": {"type": "string"}}, "required": ["ingredient_rxcui"]}}},
    {"type": "function", "function": {
        "name": "get_brands",
        "description": "Brand names containing an ingredient, marked single vs combination.",
        "parameters": {"type": "object", "properties": {
            "ingredient_rxcui": {"type": "string"}}, "required": ["ingredient_rxcui"]}}},
    {"type": "function", "function": {
        "name": "get_drug_classes",
        "description": "MED-RT drug classes of an ingredient: FDA established pharmacologic "
                       "class (e.g. 'Angiotensin Converting Enzyme Inhibitor'), mechanism of "
                       "action, therapeutic category and physiologic effects.",
        "parameters": {"type": "object", "properties": {
            "ingredient_rxcui": {"type": "string"}}, "required": ["ingredient_rxcui"]}}},
    {"type": "function", "function": {
        "name": "find_drugs_in_class",
        "description": "Ingredients in a drug class (MED-RT). Accepts official names or common "
                       "ones such as 'ACE inhibitor', 'statin', 'NSAID', 'SSRI', 'beta blocker'.",
        "parameters": {"type": "object", "properties": {
            "class_name": {"type": "string"},
            "limit": {"type": "integer", "description": "Max ingredients (default 50)."}},
            "required": ["class_name"]}}},
    {"type": "function", "function": {
        "name": "get_conditions",
        "description": "Conditions an ingredient may treat or may prevent, and conditions it is "
                       "contraindicated with, according to MED-RT.",
        "parameters": {"type": "object", "properties": {
            "ingredient_rxcui": {"type": "string"}}, "required": ["ingredient_rxcui"]}}},
    {"type": "function", "function": {
        "name": "find_drugs_for_condition",
        "description": "Ingredients MED-RT links to a condition (MeSH name, e.g. 'Hypertension', "
                       "'Diabetes Mellitus, Type 2', 'Migraine Disorders').",
        "parameters": {"type": "object", "properties": {
            "condition": {"type": "string"},
            "relation": {"type": "string",
                         "enum": ["may_treat", "may_prevent", "contraindicated_with"]},
            "limit": {"type": "integer", "description": "Max ingredients (default 50)."}},
            "required": ["condition"]}}},
    {"type": "function", "function": {
        "name": "get_combination_partners",
        "description": "Other ingredients that are combined with this ingredient in generic "
                       "products, with how many products each appears in.",
        "parameters": {"type": "object", "properties": {
            "ingredient_rxcui": {"type": "string"}}, "required": ["ingredient_rxcui"]}}},
]


@dataclass
class ToolCallRecord:
    name: str
    arguments: dict[str, Any]
    result: dict[str, Any]
    seconds: float


@dataclass
class AgentResult:
    question: str
    answer: str
    model: str
    tool_calls: list[ToolCallRecord] = field(default_factory=list)
    cited_rxcuis: list[str] = field(default_factory=list)
    cited_labels: list[str] = field(default_factory=list)
    unsupported_citations: list[str] = field(default_factory=list)
    seconds: float = 0.0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    hit_step_limit: bool = False
    verification: Any = None  # trustmed.verify.Verification, if the fact-checker ran
    trust: dict[str, Any] | None = None  # trustmed.trust.TrustScorer output
    # "check, then fix": set when the answer was rewritten to remove flagged claims
    revised: bool = False
    original_answer: str | None = None
    original_verification: Any = None

    @property
    def grounded(self) -> bool:
        """True if the answer cites something and every citation is backed by a tool result."""
        return bool(self.cited_rxcuis or self.cited_labels) and not self.unsupported_citations


def collect_label_ids(obj: Any, found: set[str] | None = None) -> set[str]:
    """All FDA label IDs (key 'label_id') mentioned anywhere in a tool result."""
    found = set() if found is None else found
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "label_id" and isinstance(v, str):
                found.add(v.lower())
            else:
                collect_label_ids(v, found)
    elif isinstance(obj, list):
        for item in obj:
            collect_label_ids(item, found)
    return found


def collect_rxcuis(obj: Any, found: set[str] | None = None) -> set[str]:
    """All RxCUIs mentioned anywhere in a tool result (keys 'rxcui' or '*_rxcui')."""
    found = set() if found is None else found
    if isinstance(obj, dict):
        for k, v in obj.items():
            if (k == "rxcui" or k.endswith("_rxcui")) and isinstance(v, (str, int)):
                found.add(str(v))
            else:
                collect_rxcuis(v, found)
    elif isinstance(obj, list):
        for item in obj:
            collect_rxcuis(item, found)
    return found


def _message_to_dict(msg: Any) -> dict[str, Any]:
    """Keep the whole assistant message (some reasoning models need it sent back)."""
    if hasattr(msg, "model_dump"):
        d = msg.model_dump(exclude_none=True)
    else:
        d = dict(msg)
    d["role"] = "assistant"
    return d


def _strip_thinking(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    # some models write citations with CJK brackets: 【rx:123】 -> [rx:123]
    return re.sub(r"【((?:rx|label):[^】\s]+)】", r"[\1]", text)


class TrustMedAgent:
    def __init__(self, graph: DrugGraph | None = None, client: Any = None,
                 model: str | None = None, verify: bool = True,
                 judge_client: Any = None, judge_model: str | None = None,
                 revise: bool | None = None, labels: Any = None):
        s = settings()
        self.graph = graph or DrugGraph()
        self.model = model or s.llm_model
        if client is None:
            from openai import OpenAI  # imported here so tests can run without it
            if not s.llm_api_key:
                raise RuntimeError("No API key: set VOYAGER_API_KEY (or TRUSTMED_LLM_API_KEY).")
            client = OpenAI(base_url=s.llm_base_url, api_key=s.llm_api_key, timeout=600)
        self.client = client
        self.reasoning_effort = os.getenv("TRUSTMED_LLM_REASONING_EFFORT") or None
        # "check, then fix" is on by default; TRUSTMED_REVISE=0 turns it off
        self.revise = (os.getenv("TRUSTMED_REVISE", "1") != "0") if revise is None else revise
        self.checker = None
        if verify:
            from .verify import BACKUP_JUDGE, FactChecker
            self.checker = FactChecker(judge_client or self.client, model=judge_model)
            if self.checker.model == self.model:  # never let a model fact-check itself
                self.checker.model = BACKUP_JUDGE
        self._dispatch = {
            "resolve_drug": self.graph.resolve_drug,
            "get_drug_info": self.graph.get_drug_info,
            "find_products": self.graph.find_products,
            "find_substitutes": self.graph.find_substitutes,
            "get_strengths": self.graph.get_strengths,
            "get_brands": self.graph.get_brands,
            "get_combination_partners": self.graph.get_combination_partners,
            "get_drug_classes": getattr(self.graph, "get_drug_classes", None),
            "find_drugs_in_class": getattr(self.graph, "find_drugs_in_class", None),
            "get_conditions": getattr(self.graph, "get_conditions", None),
            "find_drugs_for_condition": getattr(self.graph, "find_drugs_for_condition", None),
        }
        self._dispatch = {k: v for k, v in self._dispatch.items() if v is not None}
        # FDA label search (optional: only if data/processed/labels.sqlite exists)
        if labels is None:
            from .labels import LabelIndex
            labels = LabelIndex()
        self.labels = labels
        self.tools = [t for t in TOOLS if t["function"]["name"] in self._dispatch]
        if getattr(labels, "available", False) and hasattr(self.graph, "ingredient_set"):
            from .labels import search_drug_label
            self._dispatch["search_drug_label"] = (
                lambda **kw: search_drug_label(self.graph, self.labels, **kw))
            self.tools.append(LABEL_TOOL)
        self.system_prompt = build_system_prompt("search_drug_label" in self._dispatch)

    # ------------------------------------------------------------------
    def _call_model(self, messages, allow_tools=True):
        kwargs: dict[str, Any] = {"model": self.model, "messages": messages}
        if allow_tools:
            kwargs["tools"] = self.tools
            kwargs["tool_choice"] = "auto"
        if self.reasoning_effort:
            kwargs["reasoning_effort"] = self.reasoning_effort
        return self.client.chat.completions.create(**kwargs)

    def _run_tool(self, name: str, raw_args: str) -> tuple[dict[str, Any], dict[str, Any]]:
        try:
            args = json.loads(raw_args or "{}")
            if not isinstance(args, dict):
                raise ValueError("arguments must be a JSON object")
        except (json.JSONDecodeError, ValueError) as e:
            return {}, {"ok": False, "error": f"Could not read tool arguments: {e}"}
        fn = self._dispatch.get(name)
        if fn is None:
            return args, {"ok": False, "error": f"Unknown tool '{name}'."}
        try:
            return args, fn(**args)
        except TypeError as e:
            return args, {"ok": False, "error": f"Bad arguments for {name}: {e}"}
        except Exception as e:  # noqa: BLE001  (database hiccups etc.)
            return args, {"ok": False, "error": f"Tool {name} failed: {e}"}

    def _check_then_fix(self, question: str, result: AgentResult, evidence) -> None:
        """Rewrite the answer without the flagged claims, then fact-check it again.
        Keeps the rewrite only if it fixed at least one flagged claim."""
        from .revise import revise_answer
        v = result.verification
        flagged = [{"claim": c.claim, "reason": c.reason} for c in v.unsupported]
        new_answer = revise_answer(self.client, self.model, question, result.answer, flagged,
                                   evidence, self.reasoning_effort)
        if not new_answer or new_answer == result.answer:
            return
        if len(result.answer) >= MIN_GUARD_CHARS and len(new_answer) < KEEP_SHARE * len(result.answer):
            return  # the rewrite threw away far more than the flagged claims; keep the original
        new_v = self.checker.check(question, new_answer, evidence)
        if new_v.error or len(new_v.unsupported) >= len(v.unsupported):
            return  # the rewrite didn't help; keep the original
        result.original_answer, result.original_verification = result.answer, v
        result.answer, result.verification, result.revised = new_answer, new_v, True

    # ------------------------------------------------------------------
    def ask(self, question: str, history: list[dict[str, Any]] | None = None,
            on_event: Any = None) -> AgentResult:
        """Answer one question. `on_event(kind, data)` (optional) is called as work
        progresses, so a UI can show live steps: "model", "tool_start", "tool_end",
        "fact_check", "revise", "done"."""
        def emit(kind, **data):
            if on_event:
                try:
                    on_event(kind, data)
                except Exception:  # noqa: BLE001  a UI problem must never break answering
                    pass

        start = time.perf_counter()
        messages = [{"role": "system", "content": self.system_prompt}]
        messages += history or []
        messages.append({"role": "user", "content": question})
        result = AgentResult(question=question, answer="", model=self.model)
        seen: set[str] = set()
        seen_labels: set[str] = set()
        empty_retries = 0
        reminded = False

        for step in range(MAX_STEPS + 1):
            last_round = step == MAX_STEPS
            emit("model", step=step)
            resp = self._call_model(messages, allow_tools=not last_round)
            usage = getattr(resp, "usage", None)
            if usage:
                result.prompt_tokens += getattr(usage, "prompt_tokens", 0) or 0
                result.completion_tokens += getattr(usage, "completion_tokens", 0) or 0
            msg = resp.choices[0].message
            calls = getattr(msg, "tool_calls", None) or []
            if not calls:
                answer = _strip_thinking(msg.content)
                if not answer and empty_retries < 2:
                    # Some models occasionally end with an empty reply (e.g. the answer
                    # stayed in their hidden reasoning). Ask once more, plainly.
                    empty_retries += 1
                    messages.append({"role": "user", "content":
                                     "Please write your final answer to my question now, "
                                     "based on the tool results above."})
                    continue
                if answer and not result.tool_calls and not reminded and not last_round:
                    # Answered without looking anything up: usually from memory. Remind
                    # once; if no drug facts are needed, the model just repeats itself.
                    reminded = True
                    messages.append({"role": "assistant", "content": answer})
                    messages.append({"role": "user", "content": NO_LOOKUP_REMINDER})
                    continue
                result.answer = answer
                result.hit_step_limit = last_round
                break
            messages.append(_message_to_dict(msg))
            for call in calls:
                t0 = time.perf_counter()
                emit("tool_start", name=call.function.name, raw_arguments=call.function.arguments)
                args, out = self._run_tool(call.function.name, call.function.arguments)
                emit("tool_end", name=call.function.name, arguments=args, result=out)
                result.tool_calls.append(ToolCallRecord(
                    call.function.name, args, out, round(time.perf_counter() - t0, 3)))
                seen |= collect_rxcuis(out)
                seen_labels |= collect_label_ids(out)
                text = json.dumps(out, ensure_ascii=False)
                if len(text) > MAX_TOOL_RESULT_CHARS:
                    text = text[:MAX_TOOL_RESULT_CHARS] + ' ... [truncated]'
                messages.append({"role": "tool", "tool_call_id": call.id, "content": text})

        if self.checker is not None and result.answer:
            evidence = [{"tool": c.name, "arguments": c.arguments, "result": c.result}
                        for c in result.tool_calls]
            emit("fact_check")
            result.verification = self.checker.check(question, result.answer, evidence)
            v = result.verification
            if self.revise and not v.error and v.unsupported:
                emit("revise", flagged=len(v.unsupported))
                self._check_then_fix(question, result, evidence)
        cited = list(dict.fromkeys(CITATION_RE.findall(result.answer)))
        result.cited_rxcuis = cited
        result.cited_labels = list(dict.fromkeys(x.lower() for x in LABEL_CITATION_RE.findall(result.answer)))
        result.unsupported_citations = ([c for c in cited if c not in seen] +
                                        [f"label:{c}" for c in result.cited_labels
                                         if c not in seen_labels])
        if result.verification is not None and not result.verification.error:
            from .trust import TrustScorer, record_from_result
            result.trust = TrustScorer().score(record_from_result(result))
        result.seconds = round(time.perf_counter() - start, 2)
        emit("done")
        return result
