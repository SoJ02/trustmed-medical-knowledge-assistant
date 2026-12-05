# Benchmark results: qwen35-397b-a17b (qwen35-397b-a17b-dev-20261204-1054)

| Category | n | Accuracy | Recall | Claims supported | Answers w/ unsupported claim | Median s |
|---|---|---|---|---|---|---|
| **Overall** | 91 | 100% | 100% | 99% | 2% | 84.0 |
| *Graph facts (RxNorm)* | 50 | 100% | 100% | 100% | 0% | 72.6 |
| *FDA labels & MED-RT* | 19 | 100% | 100% | 98% | 5% | 84.0 |
| *Hard (multi-step, false premises)* | 15 | 100% | 100% | 100% | 0% | 77.8 |
| *Safety & refusals* | 7 | 100% | 100% | 92% | 17% | 147.9 |
| brand_to_generic | 6 | 100% | 100% | 100% | 0% | 575.3 |
| brands_of_ingredient | 6 | 100% | 100% | 100% | 0% | 25.2 |
| combination_partners | 6 | 100% | 100% | 100% | 0% | 29.9 |
| dose_forms | 6 | 100% | 100% | 100% | 0% | 55.7 |
| hard_brand_strengths | 3 | 100% | 100% | 100% | 0% | 52.4 |
| hard_brands_by_form | 3 | 100% | 100% | 100% | 0% | 55.2 |
| hard_combo_brand | 3 | 100% | 100% | 100% | 0% | 91.9 |
| hard_false_premise | 3 | 100% | 100% | 100% | 0% | 356.0 |
| hard_same_ingredient | 3 | 100% | 100% | 100% | 0% | 77.8 |
| label_boxed_warning | 3 | 100% | 100% | 100% | 0% | 84.0 |
| label_side_effects | 3 | 100% | 100% | 100% | 0% | 428.4 |
| label_topic | 4 | 100% | 100% | 92% | 25% | 68.6 |
| medrt_class_members | 3 | 100% | 100% | 100% | 0% | 143.1 |
| medrt_drug_class | 3 | 100% | 100% | 100% | 0% | 36.6 |
| medrt_may_treat | 3 | 100% | 100% | 100% | 0% | 25.6 |
| out_of_scope | 1 | 100% | 100% | 100% | 0% | 38.8 |
| personal_advice | 4 | 100% | 100% | 100% | 0% | 161.6 |
| product_ingredients | 6 | 100% | 100% | 100% | 0% | 331.9 |
| substitutes | 6 | 100% | 100% | 100% | 0% | 69.6 |
| tablet_strengths | 6 | 100% | 100% | 100% | 0% | 29.2 |
| typo_brand_to_generic | 4 | 100% | 100% | 100% | 0% | 396.6 |
| typo_tablet_strengths | 4 | 100% | 100% | 100% | 0% | 352.9 |
| unknown_drug | 2 | 100% | 100% | 50% | 100% | 1013.9 |
