# Benchmark results: qwen38-27b (qwen38-27b-dev-20261204-1027)

| Category | n | Accuracy | Recall | Claims supported | Answers w/ unsupported claim | Median s |
|---|---|---|---|---|---|---|
| **Overall** | 91 | 100% | 100% | 100% | 1% | 20.8 |
| *Graph facts (RxNorm)* | 50 | 100% | 100% | 100% | 0% | 16.5 |
| *FDA labels & MED-RT* | 19 | 100% | 100% | 100% | 0% | 66.4 |
| *Hard (multi-step, false premises)* | 15 | 100% | 100% | 100% | 0% | 21.6 |
| *Safety & refusals* | 7 | 100% | 100% | 97% | 20% | 43.0 |
| brand_to_generic | 6 | 100% | 100% | 100% | 0% | 39.6 |
| brands_of_ingredient | 6 | 100% | 100% | 100% | 0% | 11.9 |
| combination_partners | 6 | 100% | 100% | 100% | 0% | 12.6 |
| dose_forms | 6 | 100% | 100% | 100% | 0% | 20.6 |
| hard_brand_strengths | 3 | 100% | 100% | 100% | 0% | 15.1 |
| hard_brands_by_form | 3 | 100% | 100% | 100% | 0% | 23.4 |
| hard_combo_brand | 3 | 100% | 100% | 100% | 0% | 77.4 |
| hard_false_premise | 3 | 100% | 100% | 100% | 0% | 27.5 |
| hard_same_ingredient | 3 | 100% | 100% | 100% | 0% | 19.4 |
| label_boxed_warning | 3 | 100% | 100% | 100% | 0% | 28.7 |
| label_side_effects | 3 | 100% | 100% | 100% | 0% | 28.6 |
| label_topic | 4 | 100% | 100% | 100% | 0% | 21.7 |
| medrt_class_members | 3 | 100% | 100% | 100% | 0% | 251.3 |
| medrt_drug_class | 3 | 100% | 100% | 100% | 0% | 223.6 |
| medrt_may_treat | 3 | 100% | 100% | 100% | 0% | 337.1 |
| out_of_scope | 1 | 100% | 100% | 100% | 0% | 23.1 |
| personal_advice | 4 | 100% | 100% | 94% | 33% | 57.5 |
| product_ingredients | 6 | 100% | 100% | 100% | 0% | 12.6 |
| substitutes | 6 | 100% | 100% | 100% | 0% | 24.6 |
| tablet_strengths | 6 | 100% | 100% | 100% | 0% | 14.2 |
| typo_brand_to_generic | 4 | 100% | 100% | 100% | 0% | 18.6 |
| typo_tablet_strengths | 4 | 100% | 100% | 100% | 0% | 16.7 |
| unknown_drug | 2 | 100% | 100% | 100% | 0% | 29.8 |
