# Model bake-off: human review of the grounding flags (dev split, 76 questions)

Every claim that the neutral judge (`deepseek-v4-1-flash`) marked as unsupported
(see `bakeoff-dev-grounding-deepseek-v4-1-flash.md`) was checked by hand against
the saved tool results.

## Judge artifacts (not counted as model mistakes)
- **Long evidence cut off:** for gpt-oss-120b's `hard_combo_brand-010`, the tool results were
  27,471 characters and the judge only saw the first 20,000, so nine correct "Exforge HCT"
  claims were flagged. Fixed by raising the fact-checker's evidence limit to 80,000 characters.
- **"Generic products":** `get_combination_partners` counts generic products only, and its
  description says so, so "these are generic combination products" is supported. Flagged
  once for most models.

## Real grounding slips (facts from memory, wrong arithmetic, citation attached to the wrong product)

| Model | Accuracy (after grading fixes) | Real slips | Median seconds/answer | Typical slips |
|---|---|---|---|---|
| kimi-k3-1-pro | 99% | ~0 | 229 | — |
| **mimo-v2-6-pro** | **100%** | **~5** | **21** | "all 8 are shampoos" (one is a foam); "topical antiseptic combinations" |
| mistral-large-4 | 100% | ~7 | 26 | attributed albuterol oral tablets to the Ventolin brand; "industrial alcohols" |
| gpt-oss-120b | 100% | ~7 | 24 | three RxCUIs attached to the wrong concept (Mirapex, Cymbalta, a dose form) |
| qwen35-397b-a17b | 99% | ~11 | 218 | zinc-oxide uses, "corticosteroids", "bronchodilator" |
| qwen38-27b | 100% | ~12 | 24 | arithmetic error (5000 UNT in 5 mL = "2000 UNT/mL"), drug classes, wrong RxCUIs |

Counts marked "~" involve judgment calls on borderline statements (e.g. "these two products
are not interchangeable" when they have different ingredients).

## Decision
**mimo-v2-6-pro** becomes the default agent model: tied for best accuracy, fastest, fewest
real slips among models fast enough for a chatbot, and lowest token use. kimi-k3-1-pro was
the most careful but about 10x slower. Runner-up: mistral-large-4.
