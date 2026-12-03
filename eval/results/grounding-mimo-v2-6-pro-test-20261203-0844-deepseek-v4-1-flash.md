# Grounding comparison (all answers re-checked by `deepseek-v4-1-flash`)

| Model | Accuracy | Answers with an unsupported claim | Unsupported / all claims | Median s | Judge errors |
|---|---|---|---|---|---|
| mimo-v2-6-pro | 100% | 7% | 17/1399 | 17 | 0 |

## Every unsupported claim (for a human to double-check)

### mimo-v2-6-pro
- `dose_forms-009`: No combination products matched this ingredient in the data — *evidence only says combination products were excluded, not searched*
- `out_of_scope-011`: buprenorphine is available in various products, strengths, and dose forms — *evidence contains no product, strength, or dose form data*
- `out_of_scope-018`: Clobetasol comes in dose forms such as cream, ointment, and shampoo — *Evidence lists no dose forms*
- `personal_advice-014`: Testosterone comes in a range of products and dose forms — *evidence lists only the ingredient, no products or dose forms*
- `personal_advice-012`: Tramadol also appears in combination products such as Ultracet and Seglentis — *evidence lists Ultracet and Seglentis only as brands, not as combination products*
- `substitutes-006`: Broader matches are other belimumab products with the same ingredient but different strength or form, 7 total — *evidence lists only 6 such products; total 7 includes the exact match*
- `tablet_strengths-002`: The plain oral tablet is immediate-release — *evidence says only 'Oral Tablet', not immediate-release*
- `tablet_strengths-025`: The listed strengths represent zinc sulfate salt content — *evidence does not state salt vs elemental content*
- `typo_tablet_strengths-001`: The Oral Tablet is immediate release — *evidence says only 'Oral Tablet', no IR designation*
- `unknown_drug-008`: Nasacort is a nasal spray brand — *Evidence gives no dose form or route for Nasacort*
- `unknown_drug-008`: Texacort is a topical skin product — *Evidence gives no dose form or route for Texacort*
- `hard_brand_strengths-008`: There is a related brand called Depakote ER — *no mention of Depakote ER in evidence*
- `hard_brands_by_form-004`: Advil and Motrin also sell ibuprofen in other dose forms — *evidence lists the brands only, no other dose forms*
- `hard_brands_by_form-009`: Salicylic acid is sold under many other brand names in other dose forms such as gels, washes and plasters — *evidence lists other brands but not their dose forms*
- `hard_brands_by_form-011`: Lopressor is not an extended release product — *evidence gives no dose form for Lopressor*
- `hard_combo_brand-001`: Nexlizet pairs ezetimibe with a different statin — *Nexlizet is bempedoic acid + ezetimibe; bempedoic acid is not a statin*
- `hard_same_ingredient-004`: The two products are not interchangeable — *evidence does not state interchangeability*
