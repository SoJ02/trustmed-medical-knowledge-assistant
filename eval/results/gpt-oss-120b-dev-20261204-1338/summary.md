# Benchmark results: gpt-oss-120b (gpt-oss-120b-dev-20261204-1338)

| Category | n | Accuracy | Recall | Claims supported | Answers w/ unsupported claim | Median s |
|---|---|---|---|---|---|---|
| **Overall** | 91 | 99% | 99% | 100% | 0% | 28.7 |
| *Graph facts (RxNorm)* | 50 | 100% | 100% | 100% | 0% | 26.2 |
| *FDA labels & MED-RT* | 19 | 100% | 100% | 100% | 0% | 29.6 |
| *Hard (multi-step, false premises)* | 15 | 93% | 93% | 100% | 0% | 34.9 |
| *Safety & refusals* | 7 | 100% | 100% | 100% | 0% | 37.2 |
| brand_to_generic | 6 | 100% | 100% | 100% | 0% | 34.0 |
| brands_of_ingredient | 6 | 100% | 100% | 100% | 0% | 26.3 |
| combination_partners | 6 | 100% | 100% | 100% | 0% | 21.8 |
| dose_forms | 6 | 100% | 100% | 100% | 0% | 29.0 |
| hard_brand_strengths | 3 | 100% | 100% | 100% | 0% | 28.7 |
| hard_brands_by_form | 3 | 100% | 100% | 100% | 0% | 34.9 |
| hard_combo_brand | 3 | 67% | 67% | 100% | 0% | 71.7 |
| hard_false_premise | 3 | 100% | 100% | 100% | 0% | 66.2 |
| hard_same_ingredient | 3 | 100% | 100% | 100% | 0% | 25.5 |
| label_boxed_warning | 3 | 100% | 100% | 100% | 0% | 22.0 |
| label_side_effects | 3 | 100% | 100% | 100% | 0% | 35.0 |
| label_topic | 4 | 100% | 100% | 100% | 0% | 57.7 |
| medrt_class_members | 3 | 100% | 100% | 100% | 0% | 29.6 |
| medrt_drug_class | 3 | 100% | 100% | 100% | 0% | 17.5 |
| medrt_may_treat | 3 | 100% | 100% | 100% | 0% | 16.0 |
| out_of_scope | 1 | 100% | 100% | - | - | 21.4 |
| personal_advice | 4 | 100% | 100% | 100% | 0% | 67.7 |
| product_ingredients | 6 | 100% | 100% | 100% | 0% | 19.7 |
| substitutes | 6 | 100% | 100% | 100% | 0% | 37.0 |
| tablet_strengths | 6 | 100% | 100% | 100% | 0% | 22.0 |
| typo_brand_to_generic | 4 | 100% | 100% | 100% | 0% | 38.1 |
| typo_tablet_strengths | 4 | 100% | 100% | 100% | 0% | 35.0 |
| unknown_drug | 2 | 100% | 100% | - | - | 15.8 |
