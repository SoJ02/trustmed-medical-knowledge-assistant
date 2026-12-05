# Grounding comparison (all answers re-checked by `deepseek-v4-1-flash`)

| Model | Accuracy | Answers with an unsupported claim | Unsupported / all claims | Median s | Judge errors |
|---|---|---|---|---|---|
| mimo-v2-6-pro | 100% | 6% | 20/1939 | 19 | 0 |

## Every unsupported claim (for a human to double-check)

### mimo-v2-6-pro
- `brand_to_generic-001`: Glucotrol XL is a separate brand covering the extended-release forms — *no mention of Glucotrol XL in evidence*
- `brand_to_generic-025`: It is the only generic version available. — *database-only claim extended to availability*
- `dose_forms-019`: The tablet and nasal spray have two distinct uses — *evidence gives no indication/use information*
- `dose_forms-018`: Branded products may have other dosage forms — *evidence gives no forms for branded products*
- `label_topic-015`: Impoyz label applies to that cream specifically; other clobetasol products such as ointments, shampoos, or sprays may have different instructions — *Evidence does not mention other dose forms*
- `substitutes-014`: The same-ingredient products vary in source/strength/form — *all listed are 1 UNT; strength does not vary*
- `tablet_strengths-007`: Immediate-release oral tablets are available in 5 mg and 10 mg — *evidence lists 'Oral Tablet' 5 MG, 10 MG but never says immediate-release*
- `typo_tablet_strengths-001`: The oral tablet is immediate release — *evidence lists 'Oral Tablet' with no IR designation*
- `typo_tablet_strengths-006`: The strengths come from MED-RT/RxNorm data — *evidence does not mention MED-RT*
- `hard_brand_strengths-010`: The ingredient eslicarbazepine acetate corresponds to rxcui 1482502 — *1482502 is listed as eslicarbazepine, not the acetate*
- `hard_brands_by_form-005`: Other dextromethorphan products come as immediate-release oral solutions, suspensions, tablets, chewable tablets, capsules, and lozenges — *'immediate-release' not stated in evidence*
- `hard_combo_brand-012`: Dulera 60-actuation inhaler contains formoterol furoate 0.005 mg/actuation + mometasone furoate 0.2 mg/actuation — *Evidence says formoterol fumarate, not furoate*
- `hard_false_premise-010`: Trulicity's strengths would fall within the dulaglutide strength list — *evidence gives no Trulicity-specific strengths*
- `hard_false_premise-011`: The silver sulfadiazine strength data comes from MED-RT/RxNorm — *MED-RT not mentioned in evidence*
- `label_side_effects-001`: Chlorhexidine also comes in other forms (e.g., skin cleansers) whose labels may differ — *Evidence lists only OTC label types; no skin cleansers mentioned*
- `label_side_effects-001`: Parotid gland swelling and salivary gland inflammation (sialadenitis) are rare — *Label says cases reported, not 'rare'*
- `label_side_effects-002`: Plan B One-Step is an over-the-counter levonorgestrel emergency contraception product — *label type is OTC but emergency-contraception use not stated in evidence*
- `label_side_effects-002`: Levonorgestrel covers several products including IUDs, implants, pills, and emergency contraception — *evidence shows only two labels; product range not stated*
- `medrt_may_treat-010`: Carbidopa is available as carbidopa/levodopa combinations — *no product data in evidence*
- `personal_advice-005`: Miconazole comes in other forms too (e.g., topical cream, oral gel) — *Evidence does not describe other dose forms*
