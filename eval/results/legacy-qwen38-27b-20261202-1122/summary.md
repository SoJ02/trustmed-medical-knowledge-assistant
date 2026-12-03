# Old vs new TrustMed on the old project's own 101 questions

Graded by the old project's own grader (`focused_dataset/eval_runner.py`).

| Question type | n | Old strict | **New strict** | Old friendly | **New friendly** |
|---|---|---|---|---|---|
| Overall | 101 | 18% | **92%** | 83% | **96%** |
| brand_to_generic | 53 | 8% | **92%** | 100% | **92%** |
| product_ingredients | 40 | 35% | **100%** | 65% | **100%** |
| products_by_ingredient | 8 | 0% | **50%** | 62% | **100%** |

Questions about drugs still in the current RxNorm prescribable list: 86/101. New system on those: strict 95%, friendly 100%.
