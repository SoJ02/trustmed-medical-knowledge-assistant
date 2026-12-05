"""
Build the drug-label search index: data/processed/labels.sqlite

Input:  openFDA drug-label bulk files in data/raw/openfda_label/ (tools/download_openfda_labels.py)
        + the graph CSVs in data/processed/ (to link labels to our drugs)

What it does:
  1. Streams every label (no need to unzip; uses little memory).
  2. Links each label to our generic/branded products, using the RxCUIs on the label
     and RxNorm's own label IDs (drug_spl_set_ids.csv).
  3. For each combination of ingredients (e.g. {lisinopril}, {lisinopril, HCTZ}) keeps
     ONE representative prescription label and ONE over-the-counter label if there is
     one. Many companies sell the same generic with nearly identical labels, so one is
     enough. "Representative", in order of priority:
       a. the drug's usual route (if most labels are for tablets taken by mouth, an
          IV-only product's label is not chosen for plain "ibuprofen")
       b. an original-application (NDA/BLA) label rather than a generic (ANDA) copy
       c. the label covering the most of our products (the main brand covers every
          strength; a repackager covers one or two)
       d. the oldest application number = the original drug (Norvasc, not a newer
          reformulation of amlodipine)
       e. the most recent version
     Brands also get their own label (Zestril -> the Zestril label), so a question about
     a brand is answered from that brand's label.
  4. Splits the useful sections (boxed warning, uses, dosing, contraindications,
     warnings, side effects, interactions, pregnancy, ...) into short passages and
     stores them in SQLite with full-text search (FTS5, BM25 ranking).

Usage (from the repo root):
    python kg/build_label_index.py                 # all 14 files (about 1-2 minutes)
    python kg/build_label_index.py --files 1       # quick test on one file
Needs: pip install ijson
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import re
import sqlite3
import sys
import time
import zipfile
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from trustmed.labels import SCHEMA  # noqa: E402  (the table layout lives next to the search code)

try:
    import ijson
except ImportError:
    sys.exit("Please run:  pip install ijson")

RAW = os.path.join("data", "raw", "openfda_label")
PROC = os.path.join("data", "processed")
DB = os.path.join(PROC, "labels.sqlite")
PASSAGE_CHARS = 900          # target passage length
MAX_INGREDIENT_SETS = 3      # a label covering more different drugs than this is a kit
MAX_SECTION_CHARS = 15000    # very long sections (mostly clinical-trial detail) are cut

# openFDA field -> section name shown to users. Order = display order.
SECTIONS = {
    "boxed_warning": "Boxed warning",
    "indications_and_usage": "Uses (indications and usage)",
    "purpose": "Purpose",
    "dosage_and_administration": "Dosage and administration",
    "dosage_forms_and_strengths": "Dosage forms and strengths",
    "contraindications": "Contraindications",
    "do_not_use": "Do not use",
    "warnings_and_cautions": "Warnings and precautions",
    "warnings": "Warnings",
    "precautions": "Precautions",
    "general_precautions": "General precautions",
    "ask_doctor": "Ask a doctor before use",
    "ask_doctor_or_pharmacist": "Ask a doctor or pharmacist before use",
    "when_using": "When using this product",
    "stop_use": "Stop use and ask a doctor",
    "adverse_reactions": "Adverse reactions (side effects)",
    "drug_interactions": "Drug interactions",
    "use_in_specific_populations": "Use in specific populations",
    "pregnancy": "Pregnancy",
    "pregnancy_or_breast_feeding": "Pregnancy or breast-feeding",
    "lactation": "Lactation",
    "nursing_mothers": "Nursing mothers",
    "pediatric_use": "Pediatric use",
    "geriatric_use": "Geriatric use",
    "overdosage": "Overdosage",
    "mechanism_of_action": "Mechanism of action",
    "drug_abuse_and_dependence": "Drug abuse and dependence",
}


def read_csv(name):
    with open(os.path.join(PROC, name), newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def clean(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text)            # stray HTML
    return re.sub(r"\s+", " ", text).strip()


def passages(text: str):
    """Split text into ~PASSAGE_CHARS chunks at sentence boundaries."""
    sentences = re.split(r"(?<=[.!?;])\s+(?=[A-Z0-9•(])", text)
    buf = ""
    for s in sentences:
        if len(buf) + len(s) > PASSAGE_CHARS and buf:
            yield buf.strip()
            buf = ""
        while len(s) > 2 * PASSAGE_CHARS:            # one giant "sentence" (lists, tables)
            yield s[:PASSAGE_CHARS * 2].strip()
            s = s[PASSAGE_CHARS * 2:]
        buf += " " + s
    if buf.strip():
        yield buf.strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--files", type=int, help="only the first N files (for testing)")
    ap.add_argument("--db", default=DB, help="where to write the SQLite file")
    ap.add_argument("--start-file", type=int, default=1,
                    help="start at this file number (1-based); for testing")
    args = ap.parse_args()

    zips = sorted(glob.glob(os.path.join(RAW, "drug-label-*.json.zip")))
    if not zips:
        sys.exit(f"No label files in {RAW}. Run tools/download_openfda_labels.py first.")
    zips = zips[args.start_file - 1:]
    if args.files:
        zips = zips[: args.files]

    # ---- our graph: products -> ingredient sets
    products = {r["rxcui"] for f in ("nodes_clinical_drug.csv", "nodes_branded_drug.csv")
                for r in read_csv(f)}
    ings = defaultdict(set)
    for r in read_csv("rels_has_ingredient.csv"):
        ings[r["drug_rxcui"]].add(r["ingredient_rxcui"])
    by_set_id = defaultdict(set)                      # RxNorm's own label links
    for r in read_csv("drug_spl_set_ids.csv"):
        if r["drug_rxcui"] in products:
            by_set_id[r["spl_set_id"]].add(r["drug_rxcui"])
    ing_name = {r["rxcui"]: r["name"] for r in read_csv("nodes_ingredient.csv")}
    brand_of_drug = {r["drug_rxcui"]: r["brand_rxcui"] for r in read_csv("rels_has_brand.csv")}

    # ---- pass 1: collect the candidate labels for every ingredient set (and brand)
    # cands[(ingredient_set, "rx"|"otc", brand_rxcui or "")] = [(route, score, file_index, set_id, meta)]
    cands = defaultdict(list)
    seen = linked = kits = 0
    start = time.time()
    for fi, path in enumerate(zips):
        with zipfile.ZipFile(path) as zf, zf.open(zf.namelist()[0]) as fh:
            for rec in ijson.items(fh, "results.item"):
                seen += 1
                of = rec.get("openfda") or {}
                set_id = rec.get("set_id")
                drugs = ({r for r in of.get("rxcui", []) if r in products}
                         | by_set_id.get(set_id, set()))
                if not drugs or not set_id:
                    continue
                linked += 1
                ptype = (of.get("product_type") or [""])[0]
                kind = "otc" if "OTC" in ptype else "rx"
                app = (of.get("application_number") or [""])[0]
                chars = sum(len(" ".join(rec[k])) for k in SECTIONS if k in rec)
                app_no = int(re.sub(r"\D", "", app) or 10**7)
                route = "/".join(sorted(of.get("route") or [])) or "?"
                by_key = defaultdict(int)             # (ingredients, kind, brand) -> products
                for d in drugs:
                    ingset = frozenset(ings.get(d, ()))
                    if ingset:
                        by_key[(ingset, kind, "")] += 1
                        if d in brand_of_drug:
                            by_key[(ingset, kind, brand_of_drug[d])] += 1
                if len({k[0] for k in by_key}) > MAX_INGREDIENT_SETS:
                    kits += 1                         # first-aid kits etc.: not about one drug
                    continue
                meta = {"set_id": set_id, "kind": kind, "application": app,
                        "effective_time": rec.get("effective_time", ""),
                        "manufacturer": (of.get("manufacturer_name") or [""])[0],
                        "brand_name": (of.get("brand_name") or [""])[0],
                        "generic_name": (of.get("generic_name") or [""])[0],
                        "drugs": sorted(drugs)}
                for key, n_products in by_key.items():
                    score = (app.startswith(("NDA", "BLA")), n_products, -app_no,
                             rec.get("effective_time", ""), chars)
                    cands[key].append((route, score, fi, set_id, meta))
                if seen % 20000 == 0:
                    print(f"  pass 1: {seen:,} labels read, {linked:,} linked to our drugs "
                          f"({time.time() - start:.0f} s)", flush=True)
    best = {}
    for key, options in cands.items():
        routes = Counter(o[0] for o in options)
        main = routes.most_common(1)[0][0]
        route, score, fi, set_id, meta = max(options, key=lambda o: (o[0] == main, o[1]))
        best[key] = (score, fi, set_id, meta)
    del cands
    chosen = defaultdict(list)                        # set_id -> [(ingredient set, brand)]
    meta_by_set = {}
    for (ingset, kind, brand), (_, fi, set_id, meta) in best.items():
        chosen[set_id].append((sorted(ingset), brand))
        meta_by_set[set_id] = (fi, meta)
    n_generic = sum(1 for k in best if not k[2])
    print(f"Pass 1 done: {seen:,} labels, {linked:,} linked to our drugs, "
          f"{n_generic:,} ingredient sets + {len(best) - n_generic:,} brands covered by "
          f"{len(chosen):,} chosen labels; {kits:,} kit labels skipped "
          f"({time.time() - start:.0f} s)")

    # ---- pass 2: store the chosen labels' sections as passages
    db_path = args.db
    for leftover in (db_path, db_path + "-journal", db_path + "-wal", db_path + "-shm"):
        if os.path.exists(leftover):      # start fresh (also clears an interrupted earlier run)
            os.remove(leftover)
    db = sqlite3.connect(db_path)
    db.executescript(SCHEMA)
    files_needed = sorted({fi for fi, _ in meta_by_set.values()})
    n_pass = 0
    for fi in files_needed:
        with zipfile.ZipFile(zips[fi]) as zf, zf.open(zf.namelist()[0]) as fh:
            for rec in ijson.items(fh, "results.item"):
                set_id = rec.get("set_id")
                if set_id not in meta_by_set or meta_by_set[set_id][0] != fi:
                    continue
                meta = meta_by_set.pop(set_id)[1]
                key = "L" + set_id.replace("-", "")[:12]
                names = sorted({ing_name.get(i, i) for s, _ in chosen[set_id] for i in s})
                title = (meta["brand_name"] or meta["generic_name"] or " / ".join(names)).strip()
                db.execute("INSERT INTO labels VALUES (?,?,?,?,?,?,?,?,?)",
                           (key, set_id, meta["kind"], title, meta["brand_name"],
                            meta["generic_name"], meta["manufacturer"], meta["application"],
                            meta["effective_time"]))
                for s, brand in chosen[set_id]:
                    db.execute("INSERT INTO label_ingredient_sets VALUES (?,?,?,?)",
                               (key, ",".join(sorted(s, key=int)), meta["kind"], brand))
                for field, sec_title in SECTIONS.items():
                    if field not in rec:
                        continue
                    text = clean(" ".join(rec[field]))[:MAX_SECTION_CHARS]
                    if len(text) < 20:
                        continue
                    db.execute("INSERT INTO label_sections VALUES (?,?,?,?)",
                               (key, field, sec_title, len(text)))
                    for k, p in enumerate(passages(text)):
                        db.execute("INSERT INTO passages VALUES (?,?,?,?)", (p, key, field, k))
                        n_pass += 1
        db.commit()
        print(f"  pass 2: file {fi + 1}/{len(zips)} stored ({n_pass:,} passages so far)", flush=True)

    n_labels = db.execute("SELECT count(*) FROM labels").fetchone()[0]
    manifest = json.load(open(os.path.join(RAW, "manifest.json")))
    for k, v in {"openfda_export_date": manifest.get("export_date", ""),
                 "labels": n_labels, "passages": n_pass, "files_read": len(zips),
                 "labels_read": seen, "labels_linked": linked}.items():
        db.execute("INSERT INTO info VALUES (?,?)", (k, str(v)))
    db.commit()
    db.execute("INSERT INTO passages(passages) VALUES ('optimize')")
    db.commit()
    db.close()
    print(f"\nDone: {n_labels:,} labels, {n_pass:,} passages -> {db_path} "
          f"({os.path.getsize(db_path) / 2**20:,.0f} MB, {time.time() - start:.0f} s total)")


if __name__ == "__main__":
    main()
