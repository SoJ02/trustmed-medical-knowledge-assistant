"""
Step 1b: sanity-check the CSVs from build_graph_csvs.py BEFORE loading Neo4j.

Two kinds of checks:
  A) Internal: does the graph make sense on its own?
     (every generic drug has ingredients, every branded drug points to a generic, ...)
  B) External: does it agree with the hand-curated ACE-inhibitor slice in
     focused_dataset/ (built earlier from the live RxNav web service)?

Usage (from the repo root):
    python kg/validate_graph_csvs.py
Exit code is 1 if any hard check fails, so this can run in CI later.
"""
from __future__ import annotations

import csv
import os
import sys
from collections import defaultdict

PROC = "data/processed"
SLICE = "focused_dataset"


def read(path):
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def main() -> None:
    failures = []

    def check(ok: bool, label: str, detail: str = "", hard: bool = True):
        mark = "PASS" if ok else ("FAIL" if hard else "NOTE")
        print(f"[{mark}] {label}" + (f"  ({detail})" if detail else ""))
        if not ok and hard:
            failures.append(label)

    nodes = {}
    for kind in ["ingredient", "precise_ingredient", "brand", "clinical_drug",
                 "branded_drug", "dose_form", "dose_form_group", "pack"]:
        nodes[kind] = {r["rxcui"]: r for r in read(f"{PROC}/nodes_{kind}.csv")}
    rel = {k: read(f"{PROC}/rels_{k}.csv") for k in
           ["has_ingredient", "branded_version_of", "has_brand", "brand_of", "has_dose_form"]}

    ingr_of = defaultdict(set)
    for r in rel["has_ingredient"]:
        ingr_of[r["drug_rxcui"]].add(r["ingredient_rxcui"])
    generic_of = {r["branded_rxcui"]: r["generic_rxcui"] for r in rel["branded_version_of"]}
    brand_of_drug = {r["drug_rxcui"]: r["brand_rxcui"] for r in rel["has_brand"]}
    brand_ingr = defaultdict(set)
    for r in rel["brand_of"]:
        brand_ingr[r["brand_rxcui"]].add(r["ingredient_rxcui"])
    form_of = defaultdict(set)
    for r in rel["has_dose_form"]:
        form_of[r["drug_rxcui"]].add(r["dose_form_rxcui"])

    # ---------------- A) internal checks ----------------
    print("\nA) Internal consistency")
    all_ids = set().union(*[set(v) for v in nodes.values()])
    dangling = [r for k in rel for r in rel[k] for col, v in r.items()
                if col.endswith("_rxcui") and v and v not in all_ids]
    check(not dangling, "every relationship points at a node that exists", f"{len(dangling)} dangling")

    scd = nodes["clinical_drug"]
    no_ing = [r for r in scd if not ingr_of.get(r)]
    check(not no_ing, "every generic drug has at least one ingredient", f"{len(no_ing)} without")
    sbd = nodes["branded_drug"]
    no_gen = [r for r in sbd if r not in generic_of]
    check(not no_gen, "every branded drug links to its generic", f"{len(no_gen)} without")
    no_brand = [r for r in sbd if r not in brand_of_drug]
    check(not no_brand, "every branded drug links to its brand name", f"{len(no_brand)} without")
    no_form = [r for r in list(scd) + list(sbd) if not form_of.get(r)]
    check(not no_form, "every drug has a dose form", f"{len(no_form)} without")
    no_strength = [r for r in rel["has_ingredient"] if not r["strength"]]
    check(not no_strength, "every drug-ingredient link has a strength", f"{len(no_strength)} without")
    mismatch = [b for b, g in generic_of.items() if b in sbd and ingr_of[b] != ingr_of[g]]
    check(not mismatch, "branded drugs have the same ingredients as their generic", f"{len(mismatch)} differ")

    # ---------------- B) compare with curated slice ----------------
    print("\nB) Agreement with the curated ACE-inhibitor slice (focused_dataset/)")
    if not os.path.isdir(SLICE):
        print("   (slice folder not found, skipping)")
    else:
        ings = read(f"{SLICE}/ingredients.csv")
        ing_ids = [r["rxcui"] for r in ings if r.get("tty", "IN") == "IN"]
        found = [i for i in ing_ids if i in nodes["ingredient"]]
        # Soft check: an ingredient with no currently marketed product is
        # (correctly) left out of the prescribable subset.
        check(len(found) == len(ing_ids), "slice ingredients exist in new graph",
              f"{len(found)}/{len(ing_ids)}", hard=False)
        for r in ings:
            if r["rxcui"] in ing_ids and r["rxcui"] not in nodes["ingredient"]:
                pin = nodes["precise_ingredient"].get(r["rxcui"])
                if pin:
                    print(f"       {r['rxcui']} '{r['name']}' is really the salt form "
                          f"'{pin['name']}' (a bug in the old slice's seed step)")
                else:
                    print(f"       missing: {r['rxcui']}  {r['name']}")

        prods = read(f"{SLICE}/products.csv")
        present = [p for p in prods if p["product_rxcui"] in scd or p["product_rxcui"] in sbd]
        missing = [p for p in prods if p not in present]
        # Not a hard failure: the slice may include products that have since been
        # discontinued, and the prescribable subset only keeps current products.
        check(not missing, "slice products exist in new graph",
              f"{len(present)}/{len(prods)} present", hard=False)
        for p in missing[:5]:
            print(f"       missing: {p['product_rxcui']}  {p['product_name']}  [{p['tty']}]")

        slice_ing = defaultdict(set)
        for r in read(f"{SLICE}/product_ingredient.csv"):
            slice_ing[r["product_rxcui"]].add(r["ingredient_rxcui"])
        compared = disagree = 0
        examples = []
        for p in present:
            pid = p["product_rxcui"]
            if pid in slice_ing:
                compared += 1
                if slice_ing[pid] != ingr_of[pid]:
                    disagree += 1
                    examples.append((p["product_name"], slice_ing[pid], ingr_of[pid]))
        check(disagree == 0, "product ingredients match the slice",
              f"{compared - disagree}/{compared} products agree")
        for name, a, b in examples[:5]:
            print(f"       {name}: slice={sorted(a)} graph={sorted(b)}")

        bg = read(f"{SLICE}/brand_generic.csv")
        ok = bad = skipped = 0
        for r in bg:
            b, i = r["brand_rxcui"], r["ingredient_rxcui"]
            if b not in nodes["brand"]:
                skipped += 1
                continue
            if i in brand_ingr[b]:
                ok += 1
            else:
                bad += 1
        check(bad == 0, "brand -> generic ingredient pairs match the slice",
              f"{ok} agree, {bad} disagree, {skipped} brands not in current subset")

    print()
    if failures:
        print(f"{len(failures)} check(s) failed.")
        sys.exit(1)
    print("All hard checks passed.")


if __name__ == "__main__":
    main()
