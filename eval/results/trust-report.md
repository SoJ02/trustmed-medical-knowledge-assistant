# Trust score: how well does it work?

Label: an answer is *trustworthy* if it was graded correct **and** the neutral judge (`deepseek-v4-1-flash`) found no unsupported claim in it.

## Learned weights (positive = raises trust)

| Clue | Weight |
|---|---|
| (intercept) | +2.83 |
| claim_support | +0.18 |
| unsupported_claims | -0.16 |
| entity_confidence | -0.07 |
| citations_ok | +0.24 |
| tool_error | -0.71 |
| no_drug_claims | +0.01 |
| background_cues | -1.48 |
| answer_length | -1.81 |

## Leave-one-model-out evaluation (trained on 5 models, tested on the 6th)

### Trust score (logistic regression on all clues)

- Answers: 546 (499 trustworthy, 47 not)
- **AUROC** (does the score rank good answers above bad ones? 0.5 = coin flip, 1.0 = perfect): **0.71**
- **Calibration error** (average gap between the score and reality; lower is better): **0.019**
- Brier score (lower is better): 0.077

| Trust score range | Answers | Average score | Actually trustworthy |
|---|---|---|---|
| 0–50 | 1 | 48 | 100% |
| 50–80 | 21 | 73 | 81% |
| 80–90 | 97 | 86 | 80% |
| 90–95 | 350 | 94 | 93% |
| 95–100 | 77 | 95 | 99% |

### Baselines (AUROC)

- Citations verified only: 0.51
- Fact-check share only: 0.52
- Old-style fixed score: 0.50
