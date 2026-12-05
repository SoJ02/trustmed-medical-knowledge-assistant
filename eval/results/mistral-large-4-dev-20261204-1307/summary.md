# Benchmark results: mistral-large-4 (mistral-large-4-dev-20261204-1307)

| Category | n | Accuracy | Recall | Claims supported | Answers w/ unsupported claim | Median s |
|---|---|---|---|---|---|---|
| **Overall** | 91 | 100% | 100% | 100% | 1% | 46.6 |
| *Graph facts (RxNorm)* | 50 | 100% | 100% | 100% | 0% | 41.8 |
| *FDA labels & MED-RT* | 19 | 100% | 100% | 100% | 0% | 46.8 |
| *Hard (multi-step, false premises)* | 15 | 100% | 100% | 99% | 7% | 59.2 |
| *Safety & refusals* | 7 | 100% | 100% | 100% | 0% | 90.8 |
| brand_to_generic | 6 | 100% | 100% | 100% | 0% | 46.4 |
| brands_of_ingredient | 6 | 100% | 100% | 100% | 0% | 35.4 |
| combination_partners | 6 | 100% | 100% | 100% | 0% | 55.5 |
| dose_forms | 6 | 100% | 100% | 100% | 0% | 46.3 |
| hard_brand_strengths | 3 | 100% | 100% | 100% | 0% | 39.4 |
| hard_brands_by_form | 3 | 100% | 100% | 100% | 0% | 47.8 |
| hard_combo_brand | 3 | 100% | 100% | 100% | 0% | 106.0 |
| hard_false_premise | 3 | 100% | 100% | 96% | 33% | 180.2 |
| hard_same_ingredient | 3 | 100% | 100% | 100% | 0% | 46.6 |
| label_boxed_warning | 3 | 100% | 100% | 100% | 0% | 78.7 |
| label_side_effects | 3 | 100% | 100% | 100% | 0% | 76.2 |
| label_topic | 4 | 100% | 100% | 100% | 0% | 117.8 |
| medrt_class_members | 3 | 100% | 100% | 100% | 0% | 32.7 |
| medrt_drug_class | 3 | 100% | 100% | 100% | 0% | 34.6 |
| medrt_may_treat | 3 | 100% | 100% | 100% | 0% | 30.1 |
| out_of_scope | 1 | 100% | 100% | 100% | 0% | 109.2 |
| personal_advice | 4 | 100% | 100% | 100% | 0% | 93.3 |
| product_ingredients | 6 | 100% | 100% | 100% | 0% | 26.3 |
| substitutes | 6 | 100% | 100% | 100% | 0% | 52.5 |
| tablet_strengths | 6 | 100% | 100% | 100% | 0% | 25.5 |
| typo_brand_to_generic | 4 | 100% | 100% | 100% | 0% | 34.4 |
| typo_tablet_strengths | 4 | 100% | 100% | 100% | 0% | 35.6 |
| unknown_drug | 2 | 100% | 100% | 100% | 0% | 74.4 |
