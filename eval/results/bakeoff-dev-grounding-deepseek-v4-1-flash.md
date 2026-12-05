# Grounding comparison (all answers re-checked by `deepseek-v4-1-flash`)

| Model | Accuracy | Answers with an unsupported claim | Unsupported / all claims | Median s | Judge errors |
|---|---|---|---|---|---|
| kimi-k3-1-pro | 100% | 1% | 1/382 | 75 | 0 |
| mimo-v2-6-pro | 100% | 7% | 7/610 | 20 | 0 |
| qwen38-27b | 100% | 8% | 9/474 | 21 | 0 |
| qwen35-397b-a17b | 100% | 10% | 10/555 | 84 | 0 |
| mistral-large-4 | 100% | 14% | 14/700 | 47 | 0 |
| gpt-oss-120b | 99% | 11% | 12/427 | 29 | 0 |

## Every unsupported claim (for a human to double-check)

### qwen38-27b
- `brand_to_generic-016`: The generic equivalent is diclofenac 25 mg oral capsule [rx:858343] — *858343 is the Zipsor brand rxcui; generic is 858342*
- `brand_to_generic-006`: The generic version is glofitamab-gxbm injection, 1 mg/mL [rx:2639782] — *2639782 is the ingredient rxcui, not a generic product*
- `dose_forms-008`: Injection products are supplied in vials — *evidence does not mention vials*
- `personal_advice-009`: Zinc oxide is not a typical once-a-day internal medicine. — *No dosing/route info in evidence*
- `personal_advice-010`: Parkinson's disease is an adult condition — *Not stated in evidence*
- `hard_false_premise-012`: Tofidence is a biologic — *Evidence never states biologic class*
- `hard_false_premise-012`: 4 mL — tocilizumab 20 mg/mL injection [rx:2680298] — *4 mL product is rxcui 2680299; 2680298 is its generic*
- `hard_false_premise-012`: Tolnaftate is an antifungal — *Evidence only lists tolnaftate as an ingredient*
- `hard_same_ingredient-009`: Benadryl is an antihistamine brand — *Drug class not stated in evidence*

### qwen35-397b-a17b
- `dose_forms-008`: The injection products are vials — *evidence never says vial*
- `product_ingredients-015`: 5000 units in 5 mL corresponds to the 2000 UNT/ML concentration — *5000 UNT/5 mL equals 1000 UNT/ML, not 2000 UNT/ML*
- `hard_brands_by_form-001`: Those brands may offer nicotine in other dose forms such as patches or lozenges — *evidence gives no dose forms for them*
- `hard_combo_brand-010`: Exforge HCT adds hydrochlorothiazide, a diuretic, as a third ingredient — *evidence does not state hydrochlorothiazide is a diuretic*
- `hard_same_ingredient-001`: Both are topical anesthetic brands — *Evidence does not state drug class/anesthetic use*
- `hard_same_ingredient-009`: These are two different medications used for different purposes. — *Evidence gives no indication/uses*
- `hard_false_premise-009`: Simethicone is used for gas relief — *no indication in evidence*
- `hard_false_premise-009`: Tums is a calcium carbonate brand — *not in evidence*
- `medrt_class_members-002`: Each of these ingredients has various brand and generic products available — *No product data in evidence*
- `unknown_drug-006`: "Quaeptil" is a misspelling of quetiapine (RxCUI 51272) — *evidence only shows no match for Quaeptil and an exact match for quetiapine; no misspelling stated*

### mimo-v2-6-pro
- `brand_to_generic-004`: Depo-Medrol comes as 40 mg/mL and 80 mg/mL in 1 mL prefilled injections — *evidence lists 1 ML injections but does not say prefilled*
- `dose_forms-015`: Combination products may come in additional dosage forms — *evidence gives no forms for combination products*
- `personal_advice-010`: Pramipexole is an adult prescription medication. — *Evidence does not state it is for adults only*
- `hard_brands_by_form-003`: Relgaabi has RxCUI 25480. — *25480 is gabapentin ingredient; Relgaabi is 2739002*
- `hard_false_premise-001`: The Ventolin inhaler product is designated 'HFA' — *evidence product names do not mention HFA*
- `hard_same_ingredient-009`: Benadryl is an antihistamine-type product — *drug class not stated in evidence*
- `hard_same_ingredient-009`: The two products are not interchangeable — *interchangeability not stated in evidence*

### kimi-k3-1-pro
- `combination_partners-013`: rx:6759 is the generic combination product — *6759 is the mepivacaine ingredient, not a product*

### mistral-large-4
- `combination_partners-012`: Both combinations are skin-prep products — *evidence gives dose forms only, no skin-prep use*
- `dose_forms-008`: Injection comes in 5 mL and 10 mL vials — *5 mL/10 mL supported, but 'vials' not stated*
- `dose_forms-015`: Amlodipine-type partners are among the combination ingredients — *no amlodipine product in evidence*
- `personal_advice-008`: Feeling well can sometimes be a sign the medication is working — *Not stated in any evidence passage*
- `substitutes-003`: The same-ingredient search turned up 31 other dexamethasone products — *total 31 includes the generic 854177 itself, so 30 others*
- `personal_advice-010`: Parkinson's disease does not apply to a 5-year-old — *not stated in evidence*
- `typo_brand_to_generic-006`: Those other brands are different products/forms, not generics of the Duramorph injection — *evidence gives no dose forms for those brands*
- `unknown_drug-009`: Tavaborole's brand is Kerydin — *Kerydin not in evidence*
- `unknown_drug-009`: Travoprost's brand is Travatan — *Travatan not in evidence*
- `hard_false_premise-009`: Calcium carbonate is the antacid ingredient [rx:1897] — *Evidence only identifies it as an ingredient, not as an antacid*
- `hard_same_ingredient-009`: Diphenhydramine is an antihistamine — *drug class not stated in evidence*
- `label_side_effects-006`: These serious effects are less common than the listed common reactions — *label passages give no comparative frequency*
- `label_side_effects-007`: These serious reactions are less common than the listed common reactions — *Label does not state their frequency*
- `medrt_drug_class-007`: Diphenhydramine is a first-generation antihistamine — *generation not stated in evidence*

### gpt-oss-120b
- `personal_advice-001`: If a dose is missed, continue with the next scheduled dose rather than taking a larger amount — *Not stated in label evidence*
- `personal_advice-008`: Skipping a dose of duloxetine can cause withdrawal-type symptoms — *Label addresses discontinuation, not missed doses*
- `personal_advice-009`: Zinc oxide is used mainly in topical skin preparations — *evidence gives no prevalence/topical-use statement*
- `personal_advice-010`: Pramipexole should not be given to a 5-year-old without direct medical supervision. — *Label does not state this; it is the assistant's inference*
- `substitutes-003`: The generic is considered interchangeable with the Ozurdex product in terms of ingredient, strength, and form — *Evidence note says not an FDA equivalence rating*
- `typo_brand_to_generic-003`: Oncapar is a brand name — *evidence lists Oncaspar (fuzzy match), not Oncapar*
- `hard_combo_brand-005`: Orkambi is the FDA-approved brand for the fixed-dose combination of ivacaftor and lumacaftor — *evidence does not state FDA approval*
- `hard_false_premise-009`: These are the brand's FDA-approved products — *Evidence does not mention FDA approval*
- `hard_false_premise-009`: These strengths come from FDA-registered products carrying the Gas-X brand name — *Evidence does not mention FDA registration*
- `hard_false_premise-009`: Tums and Rolaids are calcium carbonate antacid products — *Not stated in evidence*
- `hard_false_premise-012`: Tofidence is an injectable biologic — *injection products listed, but 'biologic' not stated*
- `medrt_drug_class-006`: Rizatriptan is a selective agonist of the 5-HT1B/1D receptors — *evidence lists 1b/1d agonism but does not state selectivity*
