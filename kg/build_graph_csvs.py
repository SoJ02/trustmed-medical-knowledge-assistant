"""
Step 1 of building the TrustMed knowledge graph.

Reads the RxNorm "Current Prescribable Content" zip (public domain, no license
needed) and writes clean CSV files: one file per kind of node and one per kind
of relationship. Step 2 (load_graph.py) loads those CSVs into Neo4j.

Usage (from the repo root):
    python kg/build_graph_csvs.py
    python kg/build_graph_csvs.py --zip data/raw/RxNorm_full_prescribe_11022026.zip

Only the Python standard library is used, so no installs are needed.

----------------------------------------------------------------------------
How RxNorm is organised (the short version)
----------------------------------------------------------------------------
Every drug concept has an ID called an RxCUI and a "term type" (TTY):
    IN    ingredient                 lisinopril
    PIN   precise ingredient         lisinopril dihydrate
    BN    brand name                 Zestril
    SCD   clinical (generic) drug    lisinopril 10 MG Oral Tablet
    SBD   branded drug               Zestril 10 MG Oral Tablet
    DF    dose form                  Oral Tablet
    DFG   dose form group            Oral Product
    GPCK  generic pack, BPCK branded pack (e.g. a dose pack / kit)
RxNorm also has "in-between" concepts (SCDC = "lisinopril 10 MG", SCDF =
"lisinopril Oral Tablet", ...). We read them to get strengths but don't keep
them as nodes: they make the graph harder to query without adding facts.

In RXNREL.RRF a row  RXCUI1 | ... | RXCUI2 | ... | RELA  is read as
    "RXCUI2  RELA  RXCUI1"
e.g. (RXCUI1=lisinopril, RELA=has_ingredient, RXCUI2=lisinopril 10 MG) means
"lisinopril 10 MG has_ingredient lisinopril". Reading it backwards is an easy
mistake that silently swaps products and ingredients.
"""
from __future__ import annotations

import argparse
import csv
import glob
import io
import json
import os
import re
import sys
import zipfile
from collections import defaultdict

# TTY -> graph label for concepts we keep as nodes
NODE_TTYS = {
    "IN": "Ingredient",
    "PIN": "PreciseIngredient",
    "BN": "Brand",
    "SCD": "ClinicalDrug",
    "SBD": "BrandedDrug",
    "DF": "DoseForm",
    "DFG": "DoseFormGroup",
    "GPCK": "Pack",
    "BPCK": "Pack",
}
# Concepts we read only as stepping stones (to get ingredient strengths)
HELPER_TTYS = {"SCDC"}
# Extra names used later for matching what users type (entity linking)
SYNONYM_TTYS = {"SY", "TMSY", "PSN"}

DRUG_LABELS = {"ClinicalDrug", "BrandedDrug", "Pack"}


def rrf_rows(zf: zipfile.ZipFile, name: str):
    """Yield each row of an RRF file inside the zip as a list of fields."""
    path = next(n for n in zf.namelist() if n.endswith("/" + name) or n == name)
    with zf.open(path) as raw:
        for line in io.TextIOWrapper(raw, encoding="utf-8"):
            yield line.rstrip("\n").split("|")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--zip", help="RxNorm prescribable zip (default: newest in data/raw)")
    ap.add_argument("--out", default="data/processed", help="output folder")
    args = ap.parse_args()

    zip_path = args.zip or (sorted(glob.glob("data/raw/RxNorm_full_prescribe_*.zip")) or [None])[-1]
    if not zip_path or not os.path.exists(zip_path):
        sys.exit("Could not find the RxNorm zip. Put it in data/raw/ or pass --zip.")
    m = re.search(r"(\d{2})(\d{2})(\d{4})", os.path.basename(zip_path))
    release = f"{m.group(3)}-{m.group(1)}-{m.group(2)}" if m else "unknown"
    os.makedirs(args.out, exist_ok=True)
    print(f"Reading {zip_path} (RxNorm release {release})")
    zf = zipfile.ZipFile(zip_path)

    # ------------------------------------------------------------------
    # 1) RXNCONSO: names and term types
    # cols: 0 RXCUI, 11 SAB, 12 TTY, 13 CODE, 14 STR, 16 SUPPRESS
    # ------------------------------------------------------------------
    tty: dict[str, str] = {}            # rxcui -> main term type
    name: dict[str, str] = {}           # rxcui -> preferred name
    synonyms = defaultdict(set)         # rxcui -> other names
    psn: dict[str, str] = {}            # rxcui -> "prescribable name"
    unii = defaultdict(set)             # ingredient rxcui -> FDA UNII codes
    for f in rrf_rows(zf, "RXNCONSO.RRF"):
        rxcui, sab, t, code, s, suppress = f[0], f[11], f[12], f[13], f[14], f[16]
        if suppress not in ("N", ""):
            continue
        if sab == "RXNORM":
            if t in NODE_TTYS or t in HELPER_TTYS:
                tty[rxcui], name[rxcui] = t, s
            elif t in SYNONYM_TTYS:
                synonyms[rxcui].add(s)
                if t == "PSN":
                    psn[rxcui] = s
        elif sab == "MTHSPL" and t == "SU":
            unii[rxcui].add(code)  # substance code used by FDA / openFDA

    # ------------------------------------------------------------------
    # 2) RXNSAT: attributes (strengths, schedules, label IDs)
    # cols: 0 RXCUI, 8 ATN (attribute name), 9 SAB, 10 ATV (value)
    # ------------------------------------------------------------------
    attr = defaultdict(dict)            # rxcui -> {attribute: value}
    dea = defaultdict(set)              # rxcui -> DEA schedules (CII, CIV, ...)
    spl = defaultdict(set)              # drug rxcui -> DailyMed/openFDA set IDs
    keep_attrs = {
        "RXN_STRENGTH", "RXN_AVAILABLE_STRENGTH", "RXN_HUMAN_DRUG", "RXTERM_FORM",
        "RXN_BOSS_STRENGTH_NUM_VALUE", "RXN_BOSS_STRENGTH_NUM_UNIT",
        "RXN_BOSS_STRENGTH_DENOM_VALUE", "RXN_BOSS_STRENGTH_DENOM_UNIT",
    }
    for f in rrf_rows(zf, "RXNSAT.RRF"):
        rxcui, atn, sab, atv = f[0], f[8], f[9], f[10]
        if rxcui not in tty:
            continue
        if sab == "RXNORM" and atn in keep_attrs:
            attr[rxcui][atn] = atv
        elif sab == "MTHSPL" and atn == "DCSA":
            dea[rxcui].add(atv)
        elif sab == "MTHSPL" and atn == "SPL_SET_ID" and NODE_TTYS.get(tty[rxcui]) in DRUG_LABELS:
            spl[rxcui].add(atv)

    # ------------------------------------------------------------------
    # 3) RXNREL: relationships.  Row means  RXCUI2 --RELA--> RXCUI1
    # cols: 0 RXCUI1, 2 STYPE1, 4 RXCUI2, 7 RELA, 10 SAB
    # ------------------------------------------------------------------
    rel = defaultdict(set)              # (subject_tty, rela, object_tty) -> {(subj, obj)}
    for f in rrf_rows(zf, "RXNREL.RRF"):
        if f[10] != "RXNORM" or f[2] != "CUI" or not f[7]:
            continue
        obj, subj, rela = f[0], f[4], f[7]
        if subj in tty and obj in tty:
            rel[(tty[subj], rela, tty[obj])].add((subj, obj))

    def pairs(subj_tty, rela, obj_tty):
        return rel.get((subj_tty, rela, obj_tty), set())

    # ------------------------------------------------------------------
    # 4) Build nodes
    # ------------------------------------------------------------------
    def drug_row(r):
        a = attr.get(r, {})
        return {
            "rxcui": r, "name": name[r], "prescribable_name": psn.get(r, ""),
            "available_strength": a.get("RXN_AVAILABLE_STRENGTH", ""),
            "human_drug": a.get("RXN_HUMAN_DRUG", "") == "US",
            "dea_schedule": "|".join(sorted(dea.get(r, ()))),
            "synonyms": "|".join(sorted(synonyms.get(r, set()) - {name[r]})),
        }

    def simple_row(r):
        return {"rxcui": r, "name": name[r],
                "synonyms": "|".join(sorted(synonyms.get(r, set()) - {name[r]}))}

    by_tty = defaultdict(list)
    for r, t in tty.items():
        by_tty[t].append(r)

    nodes = {
        "ingredient": [{**simple_row(r), "unii": "|".join(sorted(unii.get(r, ())))} for r in by_tty["IN"]],
        "precise_ingredient": [{**simple_row(r), "unii": "|".join(sorted(unii.get(r, ())))} for r in by_tty["PIN"]],
        "brand": [simple_row(r) for r in by_tty["BN"]],
        "clinical_drug": [drug_row(r) for r in by_tty["SCD"]],
        "branded_drug": [drug_row(r) for r in by_tty["SBD"]],
        "dose_form": [simple_row(r) for r in by_tty["DF"]],
        "dose_form_group": [simple_row(r) for r in by_tty["DFG"]],
        "pack": [{**drug_row(r), "kind": "generic" if tty[r] == "GPCK" else "branded"}
                 for r in by_tty["GPCK"] + by_tty["BPCK"]],
    }

    # ------------------------------------------------------------------
    # 5) Build relationships (in plain-English direction)
    # ------------------------------------------------------------------
    # Ingredient strengths come from the SCDC "component" in between:
    #   SCD --consists_of--> SCDC --has_ingredient--> IN
    #                        SCDC --has_precise_ingredient--> PIN (optional)
    scdc_in = defaultdict(set)
    for s, i in pairs("SCDC", "has_ingredient", "IN"):
        scdc_in[s].add(i)
    scdc_pin = dict(pairs("SCDC", "has_precise_ingredient", "PIN"))

    has_ingredient = []
    seen = set()
    for scd, scdc in pairs("SCD", "consists_of", "SCDC"):
        a = attr.get(scdc, {})
        for ing in scdc_in.get(scdc, ()):
            if (scd, ing) in seen:
                continue
            seen.add((scd, ing))
            has_ingredient.append({
                "drug_rxcui": scd, "ingredient_rxcui": ing,
                "strength": a.get("RXN_STRENGTH", ""),
                "strength_value": a.get("RXN_BOSS_STRENGTH_NUM_VALUE", ""),
                "strength_unit": a.get("RXN_BOSS_STRENGTH_NUM_UNIT", ""),
                "per_value": a.get("RXN_BOSS_STRENGTH_DENOM_VALUE", ""),
                "per_unit": a.get("RXN_BOSS_STRENGTH_DENOM_UNIT", ""),
                "precise_ingredient_rxcui": scdc_pin.get(scdc, ""),
                "inherited": False,
            })

    # Branded drug -> the generic drug it is a brand of
    branded_version_of = [{"branded_rxcui": sbd, "generic_rxcui": scd}
                          for scd, sbd in pairs("SCD", "has_tradename", "SBD")]
    branded_version_of += [{"branded_rxcui": b, "generic_rxcui": g}
                           for g, b in pairs("GPCK", "has_tradename", "BPCK")]

    # Copy ingredients onto branded drugs too, so "which products contain X"
    # is one hop for both generics and brands (marked inherited=True).
    ing_by_scd = defaultdict(list)
    for row in has_ingredient:
        ing_by_scd[row["drug_rxcui"]].append(row)
    for bv in list(branded_version_of):
        for row in ing_by_scd.get(bv["generic_rxcui"], ()):
            has_ingredient.append({**row, "drug_rxcui": bv["branded_rxcui"], "inherited": True})

    rels = {
        "has_ingredient": has_ingredient,
        "branded_version_of": branded_version_of,
        "has_brand": [{"drug_rxcui": sbd, "brand_rxcui": bn}
                      for sbd, bn in pairs("SBD", "has_ingredient", "BN")],
        "brand_of": [{"brand_rxcui": bn, "ingredient_rxcui": i}
                     for i, bn in pairs("IN", "has_tradename", "BN")],
        "has_dose_form": [{"drug_rxcui": d, "dose_form_rxcui": df}
                          for t in ("SCD", "SBD", "GPCK", "BPCK")
                          for d, df in pairs(t, "has_dose_form", "DF")],
        "in_group": [{"dose_form_rxcui": df, "group_rxcui": g}
                     for df, g in pairs("DF", "isa", "DFG")],
        "form_of": [{"precise_ingredient_rxcui": p, "ingredient_rxcui": i}
                    for i, p in pairs("IN", "has_form", "PIN")],
        "contains": [{"pack_rxcui": p, "drug_rxcui": d}
                     for pt in ("GPCK", "BPCK") for dt in ("SCD", "SBD")
                     for p, d in pairs(pt, "contains", dt)],
    }

    # ------------------------------------------------------------------
    # 6) Write everything
    # ------------------------------------------------------------------
    def write(fname, rows):
        path = os.path.join(args.out, fname)
        with open(path, "w", newline="", encoding="utf-8") as fh:
            if rows:
                w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
                w.writeheader()
                w.writerows(rows)
        return len(rows)

    counts = {"nodes": {}, "relationships": {}}
    for k, rows in nodes.items():
        counts["nodes"][k] = write(f"nodes_{k}.csv", sorted(rows, key=lambda x: int(x["rxcui"])))
    for k, rows in rels.items():
        counts["relationships"][k] = write(f"rels_{k}.csv", rows)
    counts["spl_set_ids"] = write("drug_spl_set_ids.csv",
                                  [{"drug_rxcui": r, "spl_set_id": s}
                                   for r in sorted(spl, key=int) for s in sorted(spl[r])])

    info = {"source": os.path.basename(zip_path), "rxnorm_release": release, **counts}
    with open(os.path.join(args.out, "build_info.json"), "w") as fh:
        json.dump(info, fh, indent=2)
    print(json.dumps(info, indent=2))


if __name__ == "__main__":
    main()
