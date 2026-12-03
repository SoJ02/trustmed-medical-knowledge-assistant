"""
Step 2 of building the TrustMed knowledge graph: load the CSVs from
build_graph_csvs.py into Neo4j, then run a few sanity-check queries.

Usage (from the repo root, with Neo4j running):
    python kg/load_graph.py --wipe       # clear the database, then load
    python kg/load_graph.py --check-only # just run the sanity checks

Connection settings come from environment variables or a .env file in the
repo root (see .env.example):
    NEO4J_URI (default bolt://localhost:7687), NEO4J_USER, NEO4J_PASSWORD

Graph shape (every node has the extra label :Concept, a unique `rxcui`, `name`,
`name_lower`, and optional `synonyms` / `synonyms_lower`):

  (:Brand)-[:BRAND_OF]->(:Ingredient)<-[:FORM_OF]-(:PreciseIngredient)
                              ^
                              | HAS_INGREDIENT {strength, strength_value, strength_unit, ...}
                              |
  (:BrandedDrug:Drug)-[:BRANDED_VERSION_OF]->(:ClinicalDrug:Drug)
  (:BrandedDrug)-[:HAS_BRAND]->(:Brand)
  (:Drug)-[:HAS_DOSE_FORM]->(:DoseForm)-[:IN_GROUP]->(:DoseFormGroup)
  (:Pack:Drug)-[:CONTAINS]->(:Drug)
  (:GraphInfo)  one node recording which RxNorm release was loaded
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import sys

try:
    from neo4j import GraphDatabase
except ImportError:
    sys.exit("The 'neo4j' package is missing. Run:  pip install neo4j")

PROC = "data/processed"
BATCH = 5000

# file name -> (labels to give the node, extra conversions)
NODE_FILES = {
    "ingredient": "Ingredient",
    "precise_ingredient": "PreciseIngredient",
    "brand": "Brand",
    "clinical_drug": "ClinicalDrug:Drug",
    "branded_drug": "BrandedDrug:Drug",
    "pack": "Pack:Drug",
    "dose_form": "DoseForm",
    "dose_form_group": "DoseFormGroup",
}

# file name -> (from label, from column, REL TYPE, to label, to column)
REL_FILES = {
    "has_ingredient": ("Drug", "drug_rxcui", "HAS_INGREDIENT", "Ingredient", "ingredient_rxcui"),
    "branded_version_of": ("Drug", "branded_rxcui", "BRANDED_VERSION_OF", "Drug", "generic_rxcui"),
    "has_brand": ("BrandedDrug", "drug_rxcui", "HAS_BRAND", "Brand", "brand_rxcui"),
    "brand_of": ("Brand", "brand_rxcui", "BRAND_OF", "Ingredient", "ingredient_rxcui"),
    "has_dose_form": ("Drug", "drug_rxcui", "HAS_DOSE_FORM", "DoseForm", "dose_form_rxcui"),
    "in_group": ("DoseForm", "dose_form_rxcui", "IN_GROUP", "DoseFormGroup", "group_rxcui"),
    "form_of": ("PreciseIngredient", "precise_ingredient_rxcui", "FORM_OF", "Ingredient", "ingredient_rxcui"),
    "contains": ("Pack", "pack_rxcui", "CONTAINS", "Drug", "drug_rxcui"),
}

LIST_COLUMNS = {"synonyms", "dea_schedule", "unii", "nicknames"}
BOOL_COLUMNS = {"human_drug", "inherited", "via_precise_ingredient"}
NUMBER_COLUMNS = {"strength_value", "per_value"}


def load_dotenv(path=".env"):
    """Tiny .env reader so we don't need an extra package."""
    if not os.path.exists(path):
        return
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def clean(row: dict) -> dict:
    """Turn CSV strings into proper types; drop empty values."""
    out = {}
    for k, v in row.items():
        if v == "" or v is None:
            continue
        if k in LIST_COLUMNS:
            out[k] = v.split("|")
        elif k in BOOL_COLUMNS:
            out[k] = v == "True"
        elif k in NUMBER_COLUMNS:
            try:
                out[k] = float(v)
            except ValueError:
                out[k] = v
        else:
            out[k] = v
    # one text field holding every name, used by the full-text search index
    if "name" in out:
        out["search_text"] = " | ".join([out["name"]] + out.get("synonyms", []))
        # lowercase copies make exact, case-insensitive name lookups fast
        out["name_lower"] = " ".join(out["name"].lower().split())
        if out.get("synonyms"):
            out["synonyms_lower"] = [" ".join(x.lower().split()) for x in out["synonyms"]]
    return out


def read_csv(name):
    with open(os.path.join(PROC, name), newline="", encoding="utf-8") as fh:
        return [clean(r) for r in csv.DictReader(fh)]


def batches(rows):
    for i in range(0, len(rows), BATCH):
        yield rows[i:i + BATCH]


def run(session, query, **params):
    return [r.data() for r in session.run(query, **params)]


def create_schema(session):
    labels = {"Drug", "Concept"} | {lab for v in NODE_FILES.values() for lab in v.split(":")}
    for lab in sorted(labels):
        run(session, f"CREATE CONSTRAINT {lab.lower()}_rxcui IF NOT EXISTS "
                     f"FOR (n:{lab}) REQUIRE n.rxcui IS UNIQUE")
    # Every node also has the :Concept label, so any RxCUI or exact name can be
    # looked up without knowing the node type in advance.
    run(session, "CREATE INDEX concept_name_lower IF NOT EXISTS FOR (n:Concept) ON (n.name_lower)")
    # Full-text index: lets us find "lisinpril" or "zestril 10" by fuzzy search later
    run(session, """
        CREATE FULLTEXT INDEX drug_names IF NOT EXISTS
        FOR (n:Ingredient|PreciseIngredient|Brand|ClinicalDrug|BrandedDrug|Pack)
        ON EACH [n.name, n.search_text]
    """)
    run(session, "CALL db.awaitIndexes(300)")


def load(session):
    for fname, labels in NODE_FILES.items():
        rows = read_csv(f"nodes_{fname}.csv")
        first = labels.split(":")[0]
        for chunk in batches(rows):
            run(session, f"""
                UNWIND $rows AS row
                MERGE (n:{first} {{rxcui: row.rxcui}})
                SET n += row, n:{labels}:Concept
            """, rows=chunk)
        print(f"  nodes  {labels:<22} {len(rows):>7,}")

    for fname, (a_lab, a_col, rtype, b_lab, b_col) in REL_FILES.items():
        rows = read_csv(f"rels_{fname}.csv")
        props = ", ".join(f"{k}: row.{k}" for k in rel_props(rows, a_col, b_col))
        for chunk in batches(rows):
            run(session, f"""
                UNWIND $rows AS row
                MATCH (a:{a_lab} {{rxcui: row.{a_col}}})
                MATCH (b:{b_lab} {{rxcui: row.{b_col}}})
                MERGE (a)-[r:{rtype}]->(b)
                SET r += {{{props}}}
            """, rows=chunk)
        print(f"  rels   {rtype:<22} {len(rows):>7,}")

    info = json.load(open(os.path.join(PROC, "build_info.json")))
    run(session, """
        MERGE (g:GraphInfo {id: 'trustmed'})
        SET g.source = $source, g.rxnorm_release = $release, g.loaded_at = $now
    """, source=info["source"], release=info["rxnorm_release"],
        now=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"))


def load_medrt(session):
    """Drug classes and drug-condition links from MED-RT (kg/build_medrt_csvs.py)."""
    if not os.path.exists(os.path.join(PROC, "nodes_drug_class.csv")):
        print("  (no MED-RT files; run kg/build_medrt_csvs.py to add drug classes)")
        return
    run(session, "CREATE CONSTRAINT drugclass_nui IF NOT EXISTS FOR (n:DrugClass) REQUIRE n.nui IS UNIQUE")
    run(session, "CREATE CONSTRAINT condition_mesh IF NOT EXISTS FOR (n:Condition) REQUIRE n.mesh_id IS UNIQUE")
    run(session, """CREATE FULLTEXT INDEX class_condition_names IF NOT EXISTS
                    FOR (n:DrugClass|Condition) ON EACH [n.name, n.display_name, n.search_text]""")
    steps = [
        ("nodes_drug_class.csv", """UNWIND $rows AS row MERGE (c:DrugClass {nui: row.nui})
            SET c.name = row.name, c.display_name = row.display_name,
                c.class_type = row.class_type, c.name_lower = toLower(row.display_name),
                c.synonyms = row.synonyms, c.nicknames = row.nicknames,
                c.search_text = reduce(t = row.display_name, x IN coalesce(row.synonyms, []) +
                                       coalesce(row.nicknames, []) | t + ' | ' + x),
                c.names_lower = [x IN [row.display_name] + coalesce(row.synonyms, []) +
                                 coalesce(row.nicknames, []) | toLower(x)]""", "DrugClass"),
        ("nodes_condition.csv", """UNWIND $rows AS row MERGE (c:Condition {mesh_id: row.mesh_id})
            SET c.name = row.name, c.name_lower = toLower(row.name)""", "Condition"),
        ("rels_ingredient_class.csv", """UNWIND $rows AS row
            MATCH (i:Ingredient {rxcui: row.ingredient_rxcui}) MATCH (c:DrugClass {nui: row.nui})
            MERGE (i)-[r:IN_CLASS]->(c)
            SET r.class_type = row.class_type, r.source = row.source,
                r.via_precise_ingredient = row.via_precise_ingredient""", "IN_CLASS"),
        ("rels_class_parent.csv", """UNWIND $rows AS row
            MATCH (c:DrugClass {nui: row.child_nui}) MATCH (p:DrugClass {nui: row.parent_nui})
            MERGE (c)-[:SUBCLASS_OF]->(p)""", "SUBCLASS_OF"),
    ]
    for fname, query, label in steps:
        rows = read_csv(fname)
        for chunk in batches(rows):
            run(session, query, rows=chunk)
        print(f"  medrt  {label:<22} {len(rows):>7,}")
    rows = read_csv("rels_ingredient_condition.csv")
    for rel in ("MAY_TREAT", "MAY_PREVENT", "CONTRAINDICATED_WITH"):
        part = [r for r in rows if r["relation"] == rel]
        for chunk in batches(part):
            run(session, f"""UNWIND $rows AS row
                MATCH (i:Ingredient {{rxcui: row.ingredient_rxcui}})
                MATCH (c:Condition {{mesh_id: row.mesh_id}})
                MERGE (i)-[r:{rel}]->(c)
                SET r.source = row.source, r.via_precise_ingredient = row.via_precise_ingredient""",
                rows=chunk)
        print(f"  medrt  {rel:<22} {len(part):>7,}")
    info = json.load(open(os.path.join(PROC, "medrt_info.json")))
    run(session, "MATCH (g:GraphInfo {id: 'trustmed'}) SET g.medrt_version = $v",
        v=info["medrt_version"])


def rel_props(rows, a_col, b_col):
    """Every column except the two ID columns becomes a relationship property."""
    keys = set()
    for r in rows:
        keys.update(r.keys())
    keys -= {a_col, b_col, "search_text"}
    return sorted(keys)


def checks(session):
    print("\nSanity checks")
    print("-------------")
    info = run(session, "MATCH (g:GraphInfo) RETURN g.rxnorm_release AS release, "
                        "g.medrt_version AS medrt, g.loaded_at AS loaded")
    print("Graph info:", info[0] if info else "missing")
    for row in run(session, """
        MATCH (n) UNWIND labels(n) AS label
        WITH label WHERE label <> 'Concept'
        RETURN label, count(*) AS nodes ORDER BY nodes DESC"""):
        print(f"  {row['label']:<20} {row['nodes']:>7,}")
    print("Total relationships:",
          run(session, "MATCH ()-[r]->() RETURN count(r) AS c")[0]["c"])

    print("\n1) Generic + ingredients of Zestril:")
    for r in run(session, """
        MATCH (b:Brand {name: 'Zestril'})-[:BRAND_OF]->(i:Ingredient)
        RETURN b.name AS brand, collect(i.name) AS ingredients"""):
        print("  ", r)
    print("2) Strengths available for lisinopril tablets (generic):")
    for r in run(session, """
        MATCH (d:ClinicalDrug)-[h:HAS_INGREDIENT]->(:Ingredient {name: 'lisinopril'})
        WHERE d.name ENDS WITH 'Oral Tablet' AND COUNT { (d)-[:HAS_INGREDIENT]->() } = 1
        RETURN h.strength AS strength ORDER BY h.strength_value"""):
        print("  ", r["strength"])
    print("4) MED-RT: lisinopril's FDA drug class and what it may treat:")
    for r in run(session, """
        MATCH (i:Ingredient {name: 'lisinopril'})
        OPTIONAL MATCH (i)-[:IN_CLASS {class_type: 'EPC'}]->(c:DrugClass)
        OPTIONAL MATCH (i)-[:MAY_TREAT]->(d:Condition)
        RETURN collect(DISTINCT c.display_name) AS fda_class, collect(DISTINCT d.name) AS may_treat"""):
        print("  ", r)
    print("3) Fuzzy name search for the typo 'lisinipril':")
    for r in run(session, """
        CALL db.index.fulltext.queryNodes('drug_names', 'lisinipril~') YIELD node, score
        RETURN labels(node)[0] AS type, node.name AS name, round(score, 2) AS score LIMIT 3"""):
        print("  ", r)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wipe", action="store_true", help="delete everything in the database first")
    ap.add_argument("--check-only", action="store_true", help="skip loading, just run checks")
    args = ap.parse_args()

    load_dotenv()
    uri = os.getenv("NEO4J_URI", "bolt://localhost:7687")
    user = os.getenv("NEO4J_USER", "neo4j")
    password = os.getenv("NEO4J_PASSWORD")
    if not password:
        sys.exit("NEO4J_PASSWORD is not set. Copy .env.example to .env and fill it in.")
    database = os.getenv("NEO4J_DATABASE", "neo4j")

    driver = GraphDatabase.driver(uri, auth=(user, password))
    driver.verify_connectivity()
    print(f"Connected to {uri}")
    with driver.session(database=database) as s:
        if not args.check_only:
            existing = run(s, "MATCH (n) RETURN count(n) AS c")[0]["c"]
            if existing and not args.wipe:
                sys.exit(f"The database already has {existing:,} nodes. "
                         "Re-run with --wipe to clear it first.")
            if existing:
                print(f"Wiping {existing:,} existing nodes...")
                run(s, "MATCH (n) CALL (n) { DETACH DELETE n } IN TRANSACTIONS OF 10000 ROWS")
                for c in run(s, "SHOW CONSTRAINTS YIELD name RETURN name"):
                    run(s, f"DROP CONSTRAINT {c['name']} IF EXISTS")
                for ix in run(s, "SHOW INDEXES YIELD name, type WHERE type <> 'LOOKUP' RETURN name"):
                    run(s, f"DROP INDEX {ix['name']} IF EXISTS")
            print("Creating constraints and indexes...")
            create_schema(s)
            print("Loading...")
            load(s)
            load_medrt(s)
            run(s, "CALL db.awaitIndexes(300)")
        checks(s)
    driver.close()


if __name__ == "__main__":
    main()
