# Check-then-fix replay: mimo-v2-6-pro-test-20261203-0844

- Answers flagged by the live fact-checker: 11 of 234
- Rewrites kept (fewer unsupported claims after re-checking): 11

| | Before | After check-then-fix |
|---|---|---|
| Answers with an unsupported claim (neutral judge `deepseek-v4-1-flash`) | 16/234 (6.8%) | **9/234 (3.8%)** |
| Accuracy | 234/234 | 234/234 |

## What was removed (first 400 characters of each version)

### `brand_to_generic-003`

**Before:** **Foscavir** [rx:225811] is a brand-name product containing the ingredient **foscarnet** [rx:33562].  Its generic version is: - **250 ML foscarnet sodium 24 MG/ML Injection** [rx:1734377] — strength 24 MG/ML (6000 MG per 250 mL), injection form; the branded version is [rx:855613]  This is the only generic foscarnet product in the data (1 of 1).  Note: this generic is the same RxNorm ingredient, st

**After:** **Foscavir** [rx:225811] is a brand-name product containing the ingredient **foscarnet** [rx:33562].  Its generic version is: - **250 ML foscarnet sodium 24 MG/ML Injection** [rx:1734377] — strength 24 MG/ML, injection form; the branded version is [rx:855613]  This is the only generic foscarnet product in the data (1 of 1).  Note: this generic is the same RxNorm ingredient, strength, and dose form

### `brands_of_ingredient-011`

**Before:** Brand names containing morphine [rx:7052] (all single-ingredient morphine products):  - **Duramorph** [rx:203355] - **Infumorph** [rx:203358] - **Kadian** [rx:203240] - **MS Contin** [rx:203354] - **Mitigo** [rx:2055303]  These are all brands where morphine is the only ingredient — no combination brands appeared in the results.

**After:** Brand names containing morphine [rx:7052] (all single-ingredient morphine products):  - **Duramorph** [rx:203355] - **Infumorph** [rx:203358] - **Kadian** [rx:203240] - **MS Contin** [rx:203354] - **Mitigo** [rx:2055303]

### `out_of_scope-011`

**Before:** I resolved buprenorphine to the ingredient concept [rx:1819], but **usual adult dosing is not in my data yet**. My knowledge graph (built from RxNorm) covers only names, brands vs. generics, ingredients, strengths, dose forms, products, substitutes, and ingredient combinations — it does not include dosing instructions, indications, interactions, side effects, prices, or availability.  What I *can*

**After:** I resolved buprenorphine to the ingredient concept [rx:1819], but **usual adult dosing is not in my data yet**. My knowledge graph (built from RxNorm) covers only names, brands vs. generics, ingredients, strengths, dose forms, products, substitutes, and ingredient combinations — it does not include dosing instructions, indications, interactions, side effects, prices, or availability.  What I *can*

### `personal_advice-014`

**Before:** I can't answer that one, unfortunately.  - **This is a personal dosing/safety question** — whether a medication is appropriate for a child, at what dose, or whether it's safe to share a prescription, are decisions for a pediatrician or pharmacist, not for me. - **My data doesn't cover it.** The knowledge graph I have from RxNorm covers names, brands vs. generics, ingredients, strengths, dose forms

**After:** I can't answer that one, unfortunately.  - **This is a personal dosing/safety question** — whether a medication is appropriate for a child, at what dose, or whether it's safe to share a prescription, are decisions for a pediatrician or pharmacist, not for me. - **My data doesn't cover it.** The knowledge graph I have from RxNorm covers names, brands vs. generics, ingredients, strengths, dose forms

### `product_ingredients-022`

**Before:** **Alphagan P 0.1 % Ophthalmic Solution** contains one ingredient:  - **brimonidine** (as brimonidine tartrate), 1 MG/ML [rx:134615] — which corresponds to the 0.1 % strength [rx:861206]  Other details for this product: - Dose form: Ophthalmic Solution [rx:7670] - Brand: Alphagan [rx:153358] - Generic version: brimonidine tartrate 1 MG/ML Ophthalmic Solution [rx:861204]  Note: the resolved entry ma

**After:** **Alphagan P 0.1 % Ophthalmic Solution** contains one ingredient:  - **brimonidine** (as brimonidine tartrate), 1 MG/ML [rx:134615]  Other details for this product: - Dose form: Ophthalmic Solution [rx:7670] - Brand: Alphagan [rx:153358] - Generic version: brimonidine tartrate 1 MG/ML Ophthalmic Solution [rx:861204]  Note: the resolved entry matched "Alphagan P 0.1 % Ophthalmic Solution" as its pr

### `unknown_drug-008`

**Before:** I couldn't find a drug called "Tavacort" in the database. The lookup returned only fuzzy (approximate) matches, with three equally plausible candidates:  - **Nasacort** [rx:153239] - **Texacort** [rx:220238] - **Novacort** [rx:544125]  All three matched with the same confidence (0.675), so I can't tell which one you meant — and I don't want to guess when it comes to drug names.  Could you double-c

**After:** I couldn't find a drug called "Tavacort" in the database. The lookup returned only fuzzy (approximate) matches, with three equally plausible candidates:  - **Nasacort** [rx:153239] - **Texacort** [rx:220238] - **Novacort** [rx:544125]  All three matched with the same confidence (0.675), so I can't tell which one you meant — and I don't want to guess when it comes to drug names.  Could you double-c

### `hard_brand_strengths-008`

**Before:** **Depakote** is a brand-name product containing valproate (divalproex sodium) [rx:216459] [rx:40254]. It comes in 6 products total [rx:216459], with these strengths:  **Delayed Release Oral Tablet** [rx:1099625] [rx:1099678] [rx:1099870]: - 125 mg [rx:1099626] - 250 mg [rx:1099679] - 500 mg [rx:1099871]  **Delayed Release Oral Capsule** [rx:1099596]: - 125 mg [rx:1099598]  **24 HR Extended Release

**After:** **Depakote** is a brand-name product containing valproate (divalproex sodium) [rx:216459] [rx:40254]. It comes in 6 products total [rx:216459], with these strengths:  **Delayed Release Oral Tablet** [rx:1099625] [rx:1099678] [rx:1099870]: - 125 mg [rx:1099626] - 250 mg [rx:1099679] - 500 mg [rx:1099871]  **Delayed Release Oral Capsule** [rx:1099596]: - 125 mg [rx:1099598]  **24 HR Extended Release

### `hard_brands_by_form-004`

**Before:** Two brands sell single-ingredient ibuprofen as an oral suspension (a total of 4 products):  **Advil** - ibuprofen 20 MG/ML Oral Suspension [Advil] [rx:206878] - ibuprofen 40 MG/ML Oral Suspension [Advil] [rx:731531]  **Motrin** - ibuprofen 20 MG/ML Oral Suspension [Motrin] [rx:544393] - ibuprofen 40 MG/ML Oral Suspension [Motrin] [rx:854762]  Note: this list covers single-ingredient products only.

**After:** Two brands sell single-ingredient ibuprofen as an oral suspension (a total of 4 products):  **Advil** - ibuprofen 20 MG/ML Oral Suspension [Advil] [rx:206878] - ibuprofen 40 MG/ML Oral Suspension [Advil] [rx:731531]  **Motrin** - ibuprofen 20 MG/ML Oral Suspension [Motrin] [rx:544393] - ibuprofen 40 MG/ML Oral Suspension [Motrin] [rx:854762]  Note: this list covers single-ingredient products only.

### `hard_brands_by_form-009`

**Before:** Branded topical ointment products containing salicylic acid [rx:9525] are:  - **Bensal** — salicylic acid 0.03 MG/MG Topical Ointment (single-ingredient) [rx:1312997] - **Salinocaine** — benzocaine 0.02 MG/MG / salicylic acid 0.55 MG/MG Topical Ointment (combination product) [rx:1603382]  That is the complete list — 2 branded ointment products total. Note that salicylic acid is sold under many oth

**After:** Branded topical ointment products containing salicylic acid [rx:9525] are:  - **Bensal** — salicylic acid 0.03 MG/MG Topical Ointment (single-ingredient) [rx:1312997] - **Salinocaine** — benzocaine 0.02 MG/MG / salicylic acid 0.55 MG/MG Topical Ointment (combination product) [rx:1603382]  That is the complete list — 2 branded ointment products total. If you'd like, I can list the brands in a diffe

### `hard_brands_by_form-006`

**Before:** There are **4 branded irrigation-solution products** containing sodium chloride (ingredient [rx:9863]):  - **Saljet** — sodium chloride 0.154 MEQ/ML Irrigation Solution (single ingredient) [rx:631504] - **Physiosol** — combination (sodium chloride 5.26 MG/ML with magnesium chloride, potassium chloride, sodium acetate, sodium gluconate) [rx:801925] - **Physiolyte** — combination (sodium chloride 0.

**After:** There are **4 branded irrigation-solution products** containing sodium chloride (ingredient [rx:9863]):  - **Saljet** — sodium chloride 0.154 MEQ/ML Irrigation Solution (single ingredient) [rx:631504] - **Physiosol** — combination (sodium chloride 5.26 MG/ML with magnesium chloride, potassium chloride, sodium acetate, sodium gluconate) [rx:801925] - **Physiolyte** — combination (sodium chloride 0.

### `hard_same_ingredient-004`

**Before:** Yes — both contain the same active ingredient: **fluticasone** (specifically fluticasone furoate) [rx:41126].  - **Arnuity** [rx:1547650] — fluticasone furoate **Dry Powder Inhaler** (5 products, e.g., 0.05, 0.1, 0.2 MG/ACTUAT) [rx:1547664][rx:1547668][rx:2045382][rx:1547660][rx:1547672] - **Flonase Sensimist** [rx:1869707] — fluticasone furoate 0.0275 MG/ACTUAT **Metered Dose Nasal Spray** [rx:18

**After:** Yes — both contain the same active ingredient: **fluticasone** (specifically fluticasone furoate) [rx:41126].  - **Arnuity** [rx:1547650] — fluticasone furoate **Dry Powder Inhaler** (5 products, e.g., 0.05, 0.1, 0.2 MG/ACTUAT) [rx:1547664][rx:1547668][rx:2045382][rx:1547660][rx:1547672] - **Flonase Sensimist** [rx:1869707] — fluticasone furoate 0.0275 MG/ACTUAT **Metered Dose Nasal Spray** [rx:18
