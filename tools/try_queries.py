"""
Look up a drug in the knowledge graph and print what we know about it.

Usage (from the repo root, Neo4j running):
    python tools/try_queries.py Zestril
    python tools/try_queries.py "lisinipril"        (typos are fine)
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from trustmed.graph import DrugGraph  # noqa: E402


def show(title, data):
    print(f"\n=== {title} ===")
    print(json.dumps(data, indent=2, ensure_ascii=False))


def main():
    text = " ".join(sys.argv[1:]) or "Zestril"
    with DrugGraph() as g:
        found = g.resolve_drug(text)
        show(f"resolve_drug({text!r})", found)
        if not found["ok"]:
            return
        best = found["candidates"][0]
        rx = best.get("base_ingredient", {}).get("rxcui", best["rxcui"])
        show(f"get_drug_info({rx})", g.get_drug_info(rx))
        if best["kind"] in ("Ingredient", "PreciseIngredient"):
            show("get_strengths", g.get_strengths(rx))
            show("get_brands", g.get_brands(rx))
            show("get_combination_partners", g.get_combination_partners(rx))
            show("find_products (first 5)", g.find_products(rx, limit=5))
        elif best["kind"] in ("ClinicalDrug", "BrandedDrug"):
            show("find_substitutes", g.find_substitutes(rx))


if __name__ == "__main__":
    main()
