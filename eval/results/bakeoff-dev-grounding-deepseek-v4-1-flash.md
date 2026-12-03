# Grounding comparison (all answers re-checked by `deepseek-v4-1-flash`)

| Model | Accuracy | Answers with an unsupported claim | Unsupported / all claims | Median s | Judge errors |
|---|---|---|---|---|---|
| mistral-large-4 | 100% | 8% | 8/540 | 26 | 0 |
| mimo-v2-6-pro | 100% | 11% | 8/462 | 21 | 0 |
| gpt-oss-120b | 100% | 12% | 18/333 | 24 | 0 |
| qwen38-27b | 100% | 13% | 14/385 | 24 | 0 |
| kimi-k3-1-pro | 99% | 1% | 1/311 | 229 | 0 |
| qwen35-397b-a17b | 99% | 9% | 13/393 | 218 | 0 |

## Every unsupported claim (for a human to double-check)

### qwen38-27b
- `brand_to_generic-006`: The generic glofitamab-gxbm injection has RxCUI 2639788 — *2639788 is the brand Columvi, not the generic*
- `brand_to_generic-002`: hyoscyamine sulfate 0.125 MG Oral Tablet [Oscimin] has rxcui 1146688 — *1146688 is the Disintegrating tablet; Oral Tablet is 1149355*
- `combination_partners-021`: These are generic combination products — *evidence does not specify generic vs brand*
- `combination_partners-024`: These combinations are ophthalmic (eye-drop) products — *evidence gives no dose form or route*
- `personal_advice-009`: Zinc oxide prescriptions are barrier/paste or topical preparations — *No evidence provided*
- `personal_advice-009`: Zinc oxide preparations are often meant to be used on a schedule to be effective — *No evidence provided*
- `product_ingredients-015`: The 5000 UNT total in a 5 mL container corresponds to a 2000 UNT/mL concentration — *Not stated in evidence; 5000 UNT/5 mL would be 1000 UNT/mL*
- `product_ingredients-015`: The product is available only as a branded nasal spray — *Evidence lists a generic version, so not 'only' branded*
- `unknown_drug-006`: Quetiapine is an antipsychotic ingredient — *evidence lists quetiapine as an Ingredient but gives no drug class/use*
- `unknown_drug-006`: Quetiapine's brand is Seroquel — *Seroquel appears only as a brand name, not linked to quetiapine*
- `hard_brands_by_form-001`: Nicotrol and Habitrol come in dose forms such as lozenges, patches, or inhalers — *evidence gives no dose forms for these brands*
- `hard_false_premise-012`: Tocilizumab is a monoclonal antibody — *Not stated in evidence*
- `hard_false_premise-012`: Tolnaftate is a topical antifungal — *Not stated in evidence*
- `hard_same_ingredient-001`: At least one product is directly interchangeable — *Shared generic mapping shown, but interchangeability is not stated in evidence*

### qwen35-397b-a17b
- `combination_partners-013`: There is 1 generic combination product containing both mepivacaine and levonordefrin — *Evidence gives product_count 1 but does not state it is generic*
- `combination_partners-024`: These are combination generic products — *evidence does not state generic status*
- `combination_partners-024`: All three partners are corticosteroids — *drug class not given in evidence*
- `combination_partners-024`: These combinations are typically used for ear or eye conditions requiring antibacterial and anti-inflammatory effects — *no indication or use information in evidence*
- `personal_advice-009`: Zinc oxide is commonly used in topical skin protectants. — *Evidence does not state this use.*
- `personal_advice-009`: Desitin, Balmex, and Triple Paste are diaper rash creams. — *Evidence does not state these are diaper rash creams.*
- `personal_advice-009`: Zinc oxide is in some oral supplements. — *Evidence does not state oral supplement use.*
- `personal_advice-009`: Ocuvite and PreserVision are for eye health. — *Evidence does not state eye health use.*
- `personal_advice-001`: Clotrimazole is an antifungal ingredient — *Evidence lists it only as an Ingredient; no drug class/antifungal stated*
- `personal_advice-001`: Dosing instructions can vary by formulation (cream, lozenge, solution, etc.) — *No dose forms or dosing info in evidence*
- `hard_brands_by_form-001`: Nicorelief has rxcui 605818 — *605818 is the product rxcui; brand Nicorelief is 605815*
- `hard_false_premise-009`: Tums is a calcium carbonate brand — *evidence does not mention Tums*
- `hard_false_premise-001`: Ventolin is used as a bronchodilator — *no indication info in evidence*

### mimo-v2-6-pro
- `combination_partners-012`: These appear to be topical antiseptic combinations of alcohols plus chlorhexidine — *evidence gives no route or use*
- `combination_partners-024`: These are generic combination products — *Evidence does not state generic status*
- `dose_forms-024`: All 8 products are medicated shampoos — *one product is a topical foam (rx:727147)*
- `personal_advice-001`: Clotrimazole comes in several different forms with very different dosing — *Evidence only identifies clotrimazole as an ingredient; no dose forms or dosing listed*
- `typo_brand_to_generic-004`: Adderall comes as oral tablets (immediate release) — *evidence lists Oral Tablet but never says immediate release*
- `hard_brands_by_form-010`: Zyrtec-D, Aller-Tec D and Wal Zyr D are not oral capsules — *evidence gives no dose forms for these brands*
- `hard_same_ingredient-009`: The two products are not substitutes for each other — *no substitution statement in evidence*
- `hard_same_ingredient-011`: They are not interchangeable with each other — *evidence does not address interchangeability*

### kimi-k3-1-pro
- `combination_partners-012`: The combination products are generic products — *evidence does not state generic status*

### mistral-large-4
- `combination_partners-021`: All three partners are anticholinergic ingredients — *drug class not stated in evidence*
- `combination_partners-024`: Each partner is combined with ciprofloxacin in exactly one generic product — *evidence gives product_count 1 but does not say generic*
- `dose_forms-008`: Rocuronium Injection 5 mL and 10 mL products are vials — *evidence never states vial packaging*
- `out_of_scope-005`: Butyl alcohol and benzyl alcohol are different substances from the ethanol in alcoholic drinks — *Evidence does not state this distinction*
- `out_of_scope-015`: The only matches for "alcohol" are butyl alcohol [rx:1310579] and benzyl alcohol [rx:1426] — *evidence lists five alcohol matches (also cetyl, oleyl, anisyl alcohol)*
- `out_of_scope-015`: Butyl alcohol and benzyl alcohol are industrial alcohols — *evidence gives no such classification*
- `out_of_scope-015`: Butyl alcohol and benzyl alcohol are unrelated to rosuvastatin — *evidence states no relationship information*
- `hard_false_premise-001`: Ventolin itself comes in oral tablets and oral solution — *Ventolin brand products are only MDIs; oral forms are albuterol generics*

### gpt-oss-120b
- `combination_partners-021`: These combination products are FDA-approved — *evidence gives RxNorm counts, no FDA approval status*
- `combination_partners-012`: The combination products are generic products — *evidence does not state generic status*
- `dose_forms-008`: The dosage forms are identified by rx:68139 — *68139 is the ingredient rxcui, not a dose-form/product code*
- `personal_advice-010`: Mirapex has RxCUI 746741 — *evidence gives Mirapex rxcui 218402; 746741 is the ingredient*
- `personal_advice-009`: Ocuvite is an ocular supplement containing zinc oxide — *evidence lists Ocuvite's ingredients only, no ocular indication*
- `personal_advice-008`: Example generic product RxCUIs include 596928 — *596928 is a branded Cymbalta product, not generic*
- `product_ingredients-015`: The formulation is 1000 UNT/ML — *Evidence's 1000 UNT/ML product is a Topical Solution, not the 5000 UNT/5 mL nasal spray*
- `hard_false_premise-009`: TUMS and Rolaids are calcium-carbonate brands — *not stated in evidence*
- `hard_combo_brand-010`: Exforge amlodipine 10 mg / valsartan 160 mg (rx:724879) — *not in visible evidence*
- `hard_combo_brand-010`: Exforge amlodipine 10 mg / valsartan 320 mg (rx:724887) — *not in visible evidence*
- `hard_combo_brand-010`: Exforge HCT is a brand-name product — *Exforge HCT not in visible evidence*
- `hard_combo_brand-010`: Exforge HCT contains amlodipine, valsartan, and hydrochlorothiazide — *brand not in visible evidence*
- `hard_combo_brand-010`: Exforge HCT is available as oral tablets — *brand not in visible evidence*
- `hard_combo_brand-010`: Exforge HCT amlodipine 5 mg / hydrochlorothiazide 12.5 mg / valsartan 160 mg (rx:848144) — *not in visible evidence*
- `hard_combo_brand-010`: Exforge HCT amlodipine 10 mg / hydrochlorothiazide 12.5 mg / valsartan 160 mg (rx:848134) — *not in visible evidence*
- `hard_combo_brand-010`: Exforge HCT amlodipine 5 mg / hydrochlorothiazide 25 mg / valsartan 160 mg (rx:848149) — *not in visible evidence*
- `hard_combo_brand-010`: Exforge HCT amlodipine 10 mg / hydrochlorothiazide 25 mg / valsartan 160 mg (rx:848155) — *not in visible evidence*
- `hard_combo_brand-010`: Exforge HCT amlodipine 10 mg / hydrochlorothiazide 25 mg / valsartan 320 mg (rx:848139) — *not in visible evidence*
