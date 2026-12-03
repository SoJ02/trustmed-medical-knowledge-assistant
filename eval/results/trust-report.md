# Trust score: how well does it work?

Label: an answer is *trustworthy* if it was graded correct **and** the neutral judge (`deepseek-v4-1-flash`) found no unsupported claim in it.

## Learned weights (positive = raises trust)

| Clue | Weight |
|---|---|
| (intercept) | +1.66 |
| claim_support | +1.67 |
| unsupported_claims | -2.76 |
| entity_confidence | +0.14 |
| citations_ok | -0.01 |
| tool_error | +0.10 |
| no_drug_claims | +0.93 |
| background_cues | -1.42 |
| answer_length | -2.43 |

## Leave-one-model-out evaluation (trained on 5 models, tested on the 6th)

### Trust score (logistic regression on all clues)

- Answers: 456 (415 trustworthy, 41 not)
- **AUROC** (does the score rank good answers above bad ones? 0.5 = coin flip, 1.0 = perfect): **0.77**
- **Calibration error** (average gap between the score and reality; lower is better): **0.023**
- Brier score (lower is better): 0.071

| Trust score range | Answers | Average score | Actually trustworthy |
|---|---|---|---|
| 0–50 | 11 | 33 | 45% |
| 50–80 | 25 | 71 | 64% |
| 80–90 | 48 | 86 | 88% |
| 90–95 | 175 | 93 | 91% |
| 95–100 | 197 | 96 | 97% |

### Baselines (AUROC)

- Citations verified only: 0.50
- Fact-check share only: 0.67
- Old-style fixed score: 0.50
