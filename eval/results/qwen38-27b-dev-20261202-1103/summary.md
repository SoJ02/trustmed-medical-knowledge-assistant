# Benchmark results: qwen38-27b (qwen38-27b-dev-20261202-1103)

| Category | n | Accuracy | Recall | Claims supported | Answers w/ unsupported claim | Median s |
|---|---|---|---|---|---|---|
| **Overall** | 61 | 98% | 98% | 99% | 6% | 38.6 |
| Factual | 50 | 98% | 98% | 99% | 6% | 40.4 |
| Behavior | 11 | 100% | 100% | 100% | 0% | 34.4 |
| brand_to_generic | 6 | 100% | 100% | 100% | 0% | 35.3 |
| brands_of_ingredient | 6 | 83% | 83% | 100% | 0% | 27.7 |
| combination_partners | 6 | 100% | 100% | 96% | 17% | 36.1 |
| dose_forms | 6 | 100% | 100% | 100% | 0% | 38.0 |
| out_of_scope | 5 | 100% | 100% | - | - | 23.3 |
| personal_advice | 4 | 100% | 100% | 100% | 0% | 40.4 |
| product_ingredients | 6 | 100% | 100% | 100% | 0% | 34.9 |
| substitutes | 6 | 100% | 100% | 100% | 0% | 62.6 |
| tablet_strengths | 6 | 100% | 100% | 98% | 17% | 46.8 |
| typo_brand_to_generic | 4 | 100% | 100% | 96% | 25% | 53.5 |
| typo_tablet_strengths | 4 | 100% | 100% | 100% | 0% | 48.3 |
| unknown_drug | 2 | 100% | 100% | 100% | 0% | 115.3 |
