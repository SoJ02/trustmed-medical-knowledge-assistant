"""
Add MED-RT (Medication Reference Terminology, public domain, from the VA/NLM)
to the TrustMed knowledge graph: drug classes and drug-condition relationships.

Reads data/raw/Core_MEDRT_XML.zip and writes CSVs to data/processed/:
  nodes_drug_class.csv           MED-RT classes: EPC (FDA "established pharmacologic
                                 class"), MoA (mechanism of action), PE (physiologic
                                 effect), TC (therapeutic category)
  nodes_condition.csv            diseases/conditions (MeSH descriptors)
  rels_ingredient_class.csv      ingredient -> class
  rels_class_parent.csv          class -> broader class
  rels_ingredient_condition.csv  ingredient -> condition: MAY_TREAT, MAY_PREVENT,
                                 CONTRAINDICATED_WITH
  medrt_info.json                version and counts

Only RxNorm ingredients that are in our graph are linked. When MED-RT attaches a
class to a precise ingredient (salt form, e.g. "lisinopril anhydrous"), the link
is moved to its base ingredient (lisinopril) and marked via_precise_ingredient.

Usage (from the repo root, after build_graph_csvs.py):
    python kg/build_medrt_csvs.py
"""
from __future__ import annotations

import csv
import glob
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict

PROC = "data/processed"
# Everyday names people use that MED-RT does not list as synonyms. Added by TrustMed
# (kept separate from MED-RT's own synonyms so their origin stays clear).
COMMON_NICKNAMES = {
    "Angiotensin Converting Enzyme Inhibitor [EPC]": ["ACE inhibitor", "ACE-I"],
    "HMG-CoA Reductase Inhibitor [EPC]": ["statin"],
    "Angiotensin 2 Receptor Blocker [EPC]": ["ARB", "angiotensin receptor blocker"],
    "beta-Adrenergic Blocker [EPC]": ["beta blocker", "beta-blocker"],
    "Proton Pump Inhibitor [EPC]": ["PPI"],
    "Serotonin and Norepinephrine Reuptake Inhibitor [EPC]": ["SNRI"],
    "Monoamine Oxidase Inhibitor [EPC]": ["MAOI"],
    "Tricyclic Antidepressant [EPC]": ["TCA"],
    "Calcium Channel Blocker [EPC]": ["CCB"],
    "Opioid Agonist [EPC]": ["opioid"],
}
CLASS_TYPES = {"EPC", "MoA", "PE", "TC"}
ING_CLASS_RELS = {"has_MoA": "MoA", "has_PE": "PE", "has_TC": "TC"}  # EPC comes via "Parent Of"
CONDITION_RELS = {"may_treat": "MAY_TREAT", "may_prevent": "MAY_PREVENT",
                  "CI_with": "CONTRAINDICATED_WITH"}


def read_csv(name):
    with open(os.path.join(PROC, name), newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def write_csv(name, rows):
    with open(os.path.join(PROC, name), "w", newline="", encoding="utf-8") as fh:
        if rows:
            w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
    return len(rows)


def main():
    zips = sorted(glob.glob("data/raw/Core_MEDRT_XML*.zip"))
    if not zips:
        sys.exit("Put Core_MEDRT_XML.zip in data/raw/ first.")
    if not os.path.exists(os.path.join(PROC, "nodes_ingredient.csv")):
        sys.exit("Run kg/build_graph_csvs.py first.")
    zf = zipfile.ZipFile(zips[-1])
    xml_name = next(n for n in zf.namelist() if n.endswith(".xml"))
    print(f"Reading {zips[-1]} ({xml_name})")
    root = ET.parse(zf.open(xml_name)).getroot()
    version = root.find("namespace").findtext("version")

    ingredients = {r["rxcui"] for r in read_csv("nodes_ingredient.csv")}
    pin_to_in = {r["precise_ingredient_rxcui"]: r["ingredient_rxcui"]
                 for r in read_csv("rels_form_of.csv")}

    def to_ingredient(code):
        if code in ingredients:
            return code, False
        if code in pin_to_in:
            return pin_to_in[code], True
        return None, False

    # ---------------- concepts: classes
    classes = {}
    for c in root.iter("concept"):
        if c.findtext("namespace") != "MED-RT" or c.findtext("status") not in (None, "A"):
            continue
        cty = next((p.findtext("value") for p in c.findall("property") if p.findtext("name") == "CTY"), None)
        if cty in CLASS_TYPES:
            name = c.findtext("name")
            syns = [x.findtext("to_name") for x in c.findall("synonym")
                    if x.findtext("name") == "Synonym" and x.findtext("to_name")]
            classes[c.findtext("code")] = {
                "nui": c.findtext("code"), "name": name, "class_type": cty,
                "display_name": re.sub(r"\s*\[[A-Za-z]+\]$", "", name),
                "synonyms": "|".join(dict.fromkeys(syns)),
                "nicknames": "|".join(COMMON_NICKNAMES.get(name, []))}

    # ---------------- associations
    ing_class, class_parent, ing_cond = {}, set(), {}
    conditions = {}
    for a in root.iter("association"):
        rel = a.findtext("name")
        fns, tns = a.findtext("from_namespace"), a.findtext("to_namespace")
        fcode, tcode = a.findtext("from_code"), a.findtext("to_code")
        authority = next((q.findtext("value") for q in a.findall("qualifier")
                          if q.findtext("name") == "Authority"), "")
        if rel == "Parent Of" and fns == "MED-RT" and tns == "RxNorm" and fcode in classes \
                and classes[fcode]["class_type"] == "EPC":
            ing, via = to_ingredient(tcode)
            if ing:
                ing_class.setdefault((ing, fcode), {"ingredient_rxcui": ing, "nui": fcode,
                                                    "class_type": "EPC", "source": authority,
                                                    "via_precise_ingredient": via})
        elif rel in ING_CLASS_RELS and fns == "RxNorm" and tns == "MED-RT" and tcode in classes:
            ing, via = to_ingredient(fcode)
            if ing:
                ing_class.setdefault((ing, tcode), {"ingredient_rxcui": ing, "nui": tcode,
                                                    "class_type": classes[tcode]["class_type"],
                                                    "source": authority,
                                                    "via_precise_ingredient": via})
        elif rel == "Parent Of" and fns == "MED-RT" and tns == "MED-RT" \
                and fcode in classes and tcode in classes:
            class_parent.add((tcode, fcode))
        elif rel in CONDITION_RELS and fns == "RxNorm" and tns == "MeSH":
            ing, via = to_ingredient(fcode)
            if ing:
                conditions[tcode] = {"mesh_id": tcode, "name": a.findtext("to_name")}
                key = (ing, tcode, CONDITION_RELS[rel])
                ing_cond.setdefault(key, {"ingredient_rxcui": ing, "mesh_id": tcode,
                                          "relation": CONDITION_RELS[rel], "source": authority,
                                          "via_precise_ingredient": via})

    used = {r["nui"] for r in ing_class.values()} | {n for pair in class_parent for n in pair}
    info = {
        "source": os.path.basename(zips[-1]), "medrt_version": version,
        "drug_classes": write_csv("nodes_drug_class.csv",
                                  sorted((classes[n] for n in used), key=lambda r: r["nui"])),
        "conditions": write_csv("nodes_condition.csv",
                                sorted(conditions.values(), key=lambda r: r["mesh_id"])),
        "ingredient_class_links": write_csv("rels_ingredient_class.csv", list(ing_class.values())),
        "class_parent_links": write_csv("rels_class_parent.csv",
                                        [{"child_nui": c, "parent_nui": p} for c, p in sorted(class_parent)]),
        "ingredient_condition_links": write_csv("rels_ingredient_condition.csv", list(ing_cond.values())),
    }
    by_type = defaultdict(int)
    for r in ing_class.values():
        by_type[r["class_type"]] += 1
    by_rel = defaultdict(int)
    for r in ing_cond.values():
        by_rel[r["relation"]] += 1
    info["ingredient_class_links_by_type"] = dict(by_type)
    info["ingredient_condition_links_by_relation"] = dict(by_rel)
    info["ingredients_with_an_fda_class"] = len({r["ingredient_rxcui"] for r in ing_class.values()
                                                 if r["class_type"] == "EPC"})
    with open(os.path.join(PROC, "medrt_info.json"), "w") as fh:
        json.dump(info, fh, indent=2)
    print(json.dumps(info, indent=2))


if __name__ == "__main__":
    main()
