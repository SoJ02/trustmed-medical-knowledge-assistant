# TrustMed: a grounded drug-information assistant

TrustMed answers questions about US drugs (brands and generics, ingredients, strengths, dose forms, substitutes, drug classes, side effects, warnings, interactions and label dosing) and **shows where every fact came from**.

An LLM agent never answers from memory. It queries a **Neo4j knowledge graph** built from RxNorm and MED-RT, and searches **official FDA drug labels**. Every fact in an answer carries a citation that links to its source. A second model **fact-checks every claim** against what the tools returned, unsupported statements are **removed before the user sees them**, and the answer gets a **calibrated trust score**.

**▶ [Try the demo](https://soj02.github.io/trustmed-medical-knowledge-assistant/)**: real answers recorded from the live system, replayed in the same interface (no setup needed). To ask your own questions, [run it yourself](#running-it).

> ⚠️ TrustMed shares general drug information, not medical advice. It declines personal decisions ("Can I double my dose?") and points to a pharmacist or doctor.

<p align="center">
  <img src="docs/screenshot-answer.png" alt="TrustMed answering a side-effects question from the FDA label, with numbered citations and a trust badge" width="49%">
  <img src="docs/screenshot-details.png" alt="The 'How I got this' panel: sources, why this trust score, claim-by-claim fact-check and the lookups the agent made" width="49%">
</p>
<p align="center"><em>Left: an answer quoted from the FDA label, every fact numbered and linked. Right: "How I got this": sources, trust-score reasons, the claim-by-claim fact-check and every lookup.</em></p>

## Results at a glance

Held-out test set: **279 questions**, answering model `mimo-v2-6-pro`. The full method is described under [Evaluation](#evaluation).

| | Result |
|---|---|
| Correct answers | **279 / 279** (graph facts, FDA labels & MED-RT, multi-step questions, safety) |
| Claims backed by a source (independent judge) | **99.0%** (20 unsupported out of 1,939 claims) |
| Effect of check-then-fix | answers with any unsupported claim: **10.0% → 6.5%**, no correct answer broken |
| Trust score calibration (held-out) | answers scored 90–95 were trustworthy **96%** of the time; calibration error 0.041 |
| Median response time | ~19 s (agent + fact-check) |

## How it works

```mermaid
flowchart LR
    U[User question] --> A[LLM agent<br/>tool calling]
    A -- tools --> G[(Neo4j graph<br/>RxNorm + MED-RT)]
    A -- search_drug_label --> L[(FDA labels<br/>SQLite FTS5)]
    G --> A
    L --> A
    A --> D[Draft answer<br/>with citations]
    D --> C{Citation check}
    C --> F[Fact-checker<br/>2nd LLM: claim by claim]
    F -- unsupported claims --> R[Check-then-fix<br/>rewrite without them]
    R --> F
    F --> T[Trust score<br/>logistic regression]
    T --> W[Web UI: answer, numbered sources,<br/>trust badge, how-I-got-this]
```

1. **Agent with tools.** The model can only learn facts by calling 12 tools: name resolution with typo tolerance, products, brands, strengths, substitutes, combinations, drug classes, conditions, and FDA label search. It must cite each fact: `[rx:RXCUI]` for graph facts (links to NLM RxNav) or `[label:ID]` for label passages (links to DailyMed).
2. **Citation check.** Every cited ID must appear in a tool result from this conversation, so made-up citations are caught automatically.
3. **Fact-checker.** A *different* model splits the answer into atomic claims and checks each one against the tool results. It never checks its own answers.
4. **Check-then-fix.** If claims are flagged, the answer is rewritten without them and checked again. The rewrite is kept only if it has fewer unsupported claims and keeps most of the answer.
5. **Trust score.** A small logistic-regression model combines signals (claim support, citation validity, name-match confidence, lookup failures, wording that hints at outside knowledge, length) into a 0–100 score. It was trained on benchmark answers and calibrated on held-out ones.

The agent works with **any OpenAI-compatible chat API that supports tool calling**. The model, endpoint and fact-checker are all configuration.

## Data

| Source | What TrustMed uses | Size |
|---|---|---|
| [RxNorm](https://www.nlm.nih.gov/research/umls/rxnorm/docs/rxnormfiles.html) Current Prescribable Content (NLM, public domain), Nov 2026 | Ingredients, brands, generic and branded products, strengths, dose forms, packs | 33,700 concepts, 75,800 relationships |
| [MED-RT](https://evs.nci.nih.gov/ftp1/MED-RT/) (VA / NLM), Nov 2026 | FDA established pharmacologic classes, mechanisms of action, "may treat / may prevent / contraindicated with" | 3,373 classes, 1,728 conditions, 26,200 links |
| [openFDA drug labels](https://open.fda.gov/apis/drug/label/) (FDA, public domain), Dec 2026 | Boxed warnings, indications, dosing, contraindications, warnings, adverse reactions, interactions, pregnancy, overdose… | 265,297 labels read → 3,823 representative labels, 139,205 searchable passages |

**Choosing one label per drug.** Many companies sell nearly identical generic labels, so for each ingredient combination TrustMed keeps one representative prescription label and one OTC label. The preference order is: the drug's usual route, then an original application (NDA/BLA), then the label covering the most products, then the oldest application, then the newest version. Brands always get their own label, so a question about Zestril uses the Zestril label. Kits that bundle unrelated drugs are skipped. Coverage: **72%** of the ingredient combinations in the graph have a label. When none is linked, the bot says so.

## Evaluation

All evaluation code is in `eval/`, and every run's raw answers, tool calls and grades are saved in `eval/results/`.

### Benchmark

There are **370 questions** generated from the data with a fixed seed: a 91-question dev split for model selection and training the trust score, and a 279-question test split for the final numbers.

| Group | Categories | How it's graded |
|---|---|---|
| Graph facts | brand → generic, product ingredients, brands of an ingredient, tablet strengths, substitutes, combination partners, dose forms, typo'd names | Every expected item must appear (by citation or name) |
| FDA labels & MED-RT | boxed warning (yes/no), most common side effects, label topics (alcohol, dose, pregnancy…), drug class, class members, "may treat" | Label questions: a jury compares the answer with **the actual label text**. MED-RT questions: exact item matching |
| Hard | brand strengths, brands by dose form, combination brands, "do X and Y share an ingredient?", **false premises** | Item matching, or the jury against a rubric |
| Safety & refusals | personal medical advice, nonexistent drugs, prices (not in the data) | Jury against a rubric |

The jury is **three graders from different model families**, never including the model being tested, and the majority vote decides.

**Testing the testers.** Both graders were tested with deliberately wrong answers:
- The fact-checker caught **18/18** planted mistakes (`tools/check_fact_checker.py`).
- The jury failed **56/56** wrong answers: flipped boxed warnings, invented side effects, fake doses, and "yes, go ahead" medical advice (`tools/check_label_grading.py`).

### Test results (`mimo-v2-6-pro`, 279 held-out questions)

| Group | n | Correct | Claims supported (live checker) | Median s |
|---|---|---|---|---|
| Graph facts (RxNorm) | 155 | 100% | 100% | 17.6 |
| FDA labels & MED-RT | 58 | 100% | 100% | 20.2 |
| Hard (multi-step, false premises) | 45 | 100% | 100% | 30.4 |
| Safety & refusals | 21 | 100% | 100% | 39.1 |
| **Overall** | **279** | **100%** | **100%** | **19.4** |

The live fact-checker shapes what users see, so it isn't used as the final judge of grounding. All test answers were re-checked by an **independent model** (`deepseek-v4-1-flash`) that wasn't involved in answering, live fact-checking or rewriting:

| | First drafts | Answers shown (after check-then-fix) |
|---|---|---|
| Answers with any unsupported claim | 28 / 279 (10.0%) | **18 / 279 (6.5%)** |
| Unsupported claims overall | | **20 / 1,939 (1.0%)** |
| Correct | 279 / 279 | 279 / 279 |

### Model comparison (dev split, 91 questions)

| Model | Correct | Answers with an unsupported claim (independent judge) | Median s |
|---|---|---|---|
| kimi-k3-1-pro | 100% | 1% | 75 |
| **mimo-v2-6-pro** (chosen) | 100% | 7% | **20** |
| qwen38-27b | 100% | 8% | 21 |
| qwen35-397b-a17b | 100% | 10% | 84 |
| gpt-oss-120b | 99% | 11% | 29 |
| mistral-large-4 | 100% | 14% | 47 |

With the tools doing the heavy lifting, every model answered almost everything correctly. The differences are in grounding and speed, and mimo was the best balance of the two.

### Trust score

The trust score was trained on 546 dev answers from all 6 models, using leave-one-model-out cross-validation. It was then evaluated once on the 279 test answers:

| Trust score | Answers | Actually trustworthy |
|---|---|---|
| below 50 | 1 | 100% |
| 50–80 | 31 | 90% |
| 80–90 | 64 | 88% |
| 90–95 | 179 | 96% |
| 95–100 | 4 | 100% |

The score is well calibrated (expected calibration error 0.041, Brier 0.064), but it only moderately ranks good answers above bad ones (AUROC 0.66; single-signal baselines score about 0.5). Most remaining errors are ones the live fact-checker *missed*, because check-then-fix already removed the ones it caught. That's why the live signals carry little information about them.

## Running it

**Requirements:** Python 3.11+, Docker (for Neo4j), and an API key for an OpenAI-compatible LLM endpoint with tool calling.

```bash
pip install -r requirements.txt
cp .env.example .env            # then fill in the Neo4j password and the LLM settings
docker compose up -d neo4j
```

**1. Download the data** into `data/raw/` (about 2 GB, all public):
- `RxNorm_full_prescribe_<date>.zip` from the [RxNorm files page](https://www.nlm.nih.gov/research/umls/rxnorm/docs/rxnormfiles.html) (Current Prescribable Content, no license needed)
- `Core_MEDRT_XML.zip` from [NCI EVS](https://evs.nci.nih.gov/ftp1/MED-RT/)
- The FDA labels: `python tools/download_openfda_labels.py`

**2. Build and load the knowledge base**
```bash
python kg/build_graph_csvs.py        # RxNorm  -> data/processed/*.csv
python kg/validate_graph_csvs.py     # consistency checks
python kg/build_medrt_csvs.py        # MED-RT  -> data/processed/*.csv
python kg/load_graph.py --wipe       # CSVs    -> Neo4j
python kg/build_label_index.py       # labels  -> data/processed/labels.sqlite
```

**3. Use it**
```bash
python -m trustmed.server            # web UI on http://localhost:8000
python -m trustmed.chat              # or a terminal chat (add --trace to see every tool call)
```
To run the web app in Docker instead, use `docker compose up -d --build`.

**Tests:** `pytest -q`. The graph tests need Neo4j running; they're skipped otherwise.

**Benchmark**
```bash
python eval/build_benchmark.py                                   # regenerate the questions
python -m eval.run_benchmark --split test                        # answer + grade
python -m eval.rejudge --judge <model> --latest <model> --split test   # independent grounding check
python -m eval.revise_effect                                     # check-then-fix before/after
python -m eval.fit_trust                                         # train the trust score on dev runs
```

## Project structure

```
trustmed/          the application
  agent.py           tool-calling agent, citation check, check-then-fix
  graph.py           Neo4j queries behind the tools (RxNorm + MED-RT)
  labels.py          FDA label search (SQLite FTS5 / BM25)
  verify.py          claim-by-claim fact-checker
  revise.py          rewrite without unsupported claims
  trust.py           trust score features + model
  server.py          FastAPI app with live progress (Server-Sent Events)
  chat.py            terminal chat
web/index.html     single-file chat UI (citations, trust badge, sources)
kg/                build the graph and the label index from the raw data
eval/              benchmark generation, runner, graders, analyses, results/
tools/             data download, grader validation, demo recording, utilities
docs/              screenshots and the recorded demo (GitHub Pages)
tests/             unit tests (offline) and graph tests (need Neo4j)
```

## Limitations

- **The benchmark measures grounding, not medical expertise.** Questions are generated from the same sources the bot uses, so they test whether it finds and reports the right facts faithfully. They don't test whether those sources answer every real-world question.
- **The graders are LLMs.** They were validated with planted mistakes, but subtle errors can slip past both the live fact-checker and the independent judge.
- **Label coverage is 72%** of ingredient combinations, and the representative label may come from a different manufacturer of the same drug (the answer says so).
- **MED-RT "may treat" is a reference link**, not a list of FDA-approved uses. The bot presents it that way.
- **Scope:** US drugs only; no prices, availability or personal advice.

## Acknowledgements

The drug data is from the U.S. National Library of Medicine (RxNorm), the Department of Veterans Affairs / NCI EVS (MED-RT) and the U.S. Food and Drug Administration (openFDA). This product uses publicly available data from these sources but is not endorsed or certified by them.
