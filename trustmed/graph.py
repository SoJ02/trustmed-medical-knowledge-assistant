"""
The query layer: plain Python functions that ask the knowledge graph questions.

Every function returns a dict with "ok": True/False. Successful results always
include RxCUIs (RxNorm IDs) for every drug they mention, so later steps can
cite exactly which graph facts an answer came from. Errors come back as
{"ok": False, "error": "..."} with a hint, instead of raising, so the LLM agent
can read the message and try again.

Quick try (from the repo root, with Neo4j running):
    python tools/try_queries.py Zestril
"""
from __future__ import annotations

import difflib
import re
from typing import Any

from neo4j import GraphDatabase

from .config import settings

# Human-friendly names for node types
KIND_LABEL = {
    "Ingredient": "ingredient",
    "PreciseIngredient": "precise ingredient (salt or specific form)",
    "Brand": "brand name",
    "ClinicalDrug": "generic product",
    "BrandedDrug": "branded product",
    "Pack": "pack or kit",
    "DoseForm": "dose form",
    "DoseFormGroup": "dose form group",
}
# Most specific label first
KIND_ORDER = ["ClinicalDrug", "BrandedDrug", "Pack", "PreciseIngredient",
              "Ingredient", "Brand", "DoseForm", "DoseFormGroup"]

_LUCENE_SPECIAL = re.compile(r'([+\-&|!(){}\[\]^"~*?:\\/])')


def _kind(labels: list[str]) -> str:
    return next((k for k in KIND_ORDER if k in labels), "Unknown")


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def _fail(msg: str) -> dict[str, Any]:
    return {"ok": False, "error": msg}


class DrugGraph:
    """Read-only access to the TrustMed knowledge graph in Neo4j."""

    def __init__(self, uri=None, user=None, password=None, database=None):
        s = settings()
        self.driver = GraphDatabase.driver(
            uri or s.neo4j_uri, auth=(user or s.neo4j_user, password or s.neo4j_password))
        self.database = database or s.neo4j_database

    def close(self) -> None:
        self.driver.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _run(self, query: str, **params) -> list[dict[str, Any]]:
        with self.driver.session(database=self.database, default_access_mode="READ") as s:
            return [r.data() for r in s.run(query, **params)]

    # ------------------------------------------------------------------
    # Basics
    # ------------------------------------------------------------------
    def info(self) -> dict[str, Any]:
        rows = self._run("MATCH (g:GraphInfo) RETURN g.rxnorm_release AS rxnorm_release, "
                         "g.loaded_at AS loaded_at")
        return {"ok": bool(rows), **(rows[0] if rows else {})}

    def _node(self, rxcui: str) -> dict[str, Any] | None:
        rows = self._run("MATCH (n:Concept {rxcui: $rx}) RETURN labels(n) AS labels, "
                         "n.name AS name", rx=str(rxcui))
        if not rows:
            return None
        kind = _kind(rows[0]["labels"])
        return {"rxcui": str(rxcui), "name": rows[0]["name"], "kind": kind,
                "type": KIND_LABEL.get(kind, kind)}

    def _as_ingredient(self, rxcui: str) -> tuple[dict | None, str | None]:
        """Accept an ingredient, or a precise ingredient (mapped to its base)."""
        node = self._node(rxcui)
        if node is None:
            return None, f"No concept with RxCUI {rxcui}. Use resolve_drug first."
        if node["kind"] == "Ingredient":
            return node, None
        if node["kind"] == "PreciseIngredient":
            rows = self._run("MATCH (:PreciseIngredient {rxcui:$rx})-[:FORM_OF]->(i:Ingredient) "
                             "RETURN i.rxcui AS rxcui, i.name AS name", rx=str(rxcui))
            if rows:
                return {**rows[0], "kind": "Ingredient", "type": "ingredient",
                        "mapped_from": node["name"]}, None
        return None, (f"'{node['name']}' is a {node['type']}, not an ingredient. "
                      "Use get_drug_info on it to find its ingredients first.")

    # ------------------------------------------------------------------
    # 1) Name matching ("entity linking")
    # ------------------------------------------------------------------
    def resolve_drug(self, text: str, limit: int = 5) -> dict[str, Any]:
        """Find the graph concepts that best match what the user typed.

        Tries an exact match on names and synonyms first, then a typo-tolerant
        full-text search. Each candidate gets a confidence between 0 and 1.
        """
        t = _norm(text)
        if not t:
            return _fail("Empty drug name.")
        exact = self._run("""
            MATCH (n:Concept)
            WHERE n.name_lower = $t OR $t IN coalesce(n.synonyms_lower, [])
            RETURN n.rxcui AS rxcui, n.name AS name, labels(n) AS labels,
                   n.name_lower = $t AS on_name
            LIMIT 10""", t=t)
        cands = [{"rxcui": r["rxcui"], "name": r["name"], "kind": _kind(r["labels"]),
                  "match": "exact" if r["on_name"] else "synonym",
                  "confidence": 1.0 if r["on_name"] else 0.97} for r in exact]

        # Only guess at typos when nothing matched exactly; otherwise near-miss
        # names (e.g. "estriol" for "Zestril") are just noise.
        if not cands:
            tokens = re.findall(r"[a-z0-9.%/]+", t)
            parts = []
            for tok in tokens:
                tok = _LUCENE_SPECIAL.sub(r"\\\1", tok)
                parts.append(f"{tok}~" if tok.isalpha() and len(tok) >= 5 else tok)
            if parts:
                fuzzy = self._run("""
                    CALL db.index.fulltext.queryNodes('drug_names', $q) YIELD node, score
                    RETURN node.rxcui AS rxcui, node.name AS name, labels(node) AS labels,
                           node.name_lower AS name_lower,
                           coalesce(node.synonyms_lower, []) AS syn, score
                    LIMIT 25""", q=" ".join(parts))
                seen = {c["rxcui"] for c in cands}
                for r in fuzzy:
                    if r["rxcui"] in seen:
                        continue
                    # string similarity between what was typed and the best name
                    sim = max(difflib.SequenceMatcher(None, t, s).ratio()
                              for s in [r["name_lower"]] + r["syn"])
                    cands.append({"rxcui": r["rxcui"], "name": r["name"],
                                  "kind": _kind(r["labels"]), "match": "fuzzy",
                                  "confidence": round(0.9 * sim, 3)})
        cands.sort(key=lambda c: -c["confidence"])
        cands = cands[:limit]
        for c in cands:
            c["type"] = KIND_LABEL.get(c["kind"], c["kind"])
            if c["kind"] == "PreciseIngredient":
                base, _ = self._as_ingredient(c["rxcui"])
                if base:
                    c["base_ingredient"] = {"rxcui": base["rxcui"], "name": base["name"]}
        if not cands:
            return _fail(f"No drug found matching '{text}'.")
        return {"ok": True, "query": text, "candidates": cands}

    # ------------------------------------------------------------------
    # 2) Everything about one concept
    # ------------------------------------------------------------------
    def get_drug_info(self, rxcui: str) -> dict[str, Any]:
        """Describe any concept: its ingredients, brands, forms, generic, etc."""
        node = self._node(rxcui)
        if node is None:
            return _fail(f"No concept with RxCUI {rxcui}. Use resolve_drug first.")
        rx, kind = str(rxcui), node["kind"]
        out: dict[str, Any] = {"ok": True, **node}

        if kind == "Ingredient":
            out["brands"] = self._run("""
                MATCH (b:Brand)-[:BRAND_OF]->(:Ingredient {rxcui:$rx})
                RETURN b.rxcui AS rxcui, b.name AS name ORDER BY name""", rx=rx)
            out["precise_forms"] = self._run("""
                MATCH (p:PreciseIngredient)-[:FORM_OF]->(:Ingredient {rxcui:$rx})
                RETURN p.rxcui AS rxcui, p.name AS name ORDER BY name""", rx=rx)
            c = self._run("""
                MATCH (d:Drug)-[:HAS_INGREDIENT]->(:Ingredient {rxcui:$rx})
                RETURN sum(CASE WHEN d:ClinicalDrug THEN 1 ELSE 0 END) AS generic,
                       sum(CASE WHEN d:BrandedDrug THEN 1 ELSE 0 END) AS branded""", rx=rx)[0]
            out["product_counts"] = c

        elif kind == "PreciseIngredient":
            base, _ = self._as_ingredient(rx)
            out["base_ingredient"] = {"rxcui": base["rxcui"], "name": base["name"]} if base else None

        elif kind == "Brand":
            out["ingredients"] = self._run("""
                MATCH (:Brand {rxcui:$rx})-[:BRAND_OF]->(i:Ingredient)
                RETURN i.rxcui AS rxcui, i.name AS name ORDER BY name""", rx=rx)
            prods = self._run("""
                MATCH (d:BrandedDrug)-[:HAS_BRAND]->(:Brand {rxcui:$rx})
                OPTIONAL MATCH (d)-[:BRANDED_VERSION_OF]->(g:ClinicalDrug)
                RETURN d.rxcui AS rxcui, d.name AS name,
                       g.rxcui AS generic_rxcui, g.name AS generic_name
                ORDER BY name""", rx=rx)
            out["products"] = prods[:30]
            out["product_count"] = len(prods)

        elif kind in ("ClinicalDrug", "BrandedDrug"):
            props = self._run("""
                MATCH (d:Drug {rxcui:$rx})
                RETURN d.prescribable_name AS prescribable_name,
                       d.available_strength AS available_strength,
                       d.dea_schedule AS dea_schedule, d.human_drug AS human_drug""", rx=rx)[0]
            out.update({k: v for k, v in props.items() if v not in (None, [], "")})
            out["ingredients"] = self._ingredients_of(rx)
            out["dose_form"] = (self._run("""
                MATCH (:Drug {rxcui:$rx})-[:HAS_DOSE_FORM]->(f:DoseForm)
                RETURN f.rxcui AS rxcui, f.name AS name""", rx=rx) or [None])[0]
            if kind == "BrandedDrug":
                out["brand"] = (self._run("""
                    MATCH (:BrandedDrug {rxcui:$rx})-[:HAS_BRAND]->(b:Brand)
                    RETURN b.rxcui AS rxcui, b.name AS name""", rx=rx) or [None])[0]
                out["generic_version"] = (self._run("""
                    MATCH (:BrandedDrug {rxcui:$rx})-[:BRANDED_VERSION_OF]->(g:ClinicalDrug)
                    RETURN g.rxcui AS rxcui, g.name AS name""", rx=rx) or [None])[0]
            else:
                out["branded_versions"] = self._run("""
                    MATCH (b:BrandedDrug)-[:BRANDED_VERSION_OF]->(:ClinicalDrug {rxcui:$rx})
                    RETURN b.rxcui AS rxcui, b.name AS name ORDER BY name""", rx=rx)

        elif kind == "Pack":
            out["contents"] = self._run("""
                MATCH (:Pack {rxcui:$rx})-[:CONTAINS]->(d:Drug)
                RETURN d.rxcui AS rxcui, d.name AS name ORDER BY name""", rx=rx)
        return out

    def _ingredients_of(self, drug_rxcui: str) -> list[dict[str, Any]]:
        return self._run("""
            MATCH (:Drug {rxcui:$rx})-[h:HAS_INGREDIENT]->(i:Ingredient)
            RETURN i.rxcui AS rxcui, i.name AS name, h.strength AS strength
            ORDER BY name""", rx=str(drug_rxcui))

    # ------------------------------------------------------------------
    # 3) Products that contain an ingredient
    # ------------------------------------------------------------------
    def find_products(self, ingredient_rxcui: str, single_ingredient_only: bool = False,
                      dose_form: str | None = None, product_type: str = "all",
                      limit: int = 25) -> dict[str, Any]:
        """List products containing an ingredient.

        product_type: "all", "generic" or "branded".
        dose_form: optional text filter, e.g. "tablet", "oral solution".
        """
        ing, err = self._as_ingredient(ingredient_rxcui)
        if err:
            return _fail(err)
        if product_type not in ("all", "generic", "branded"):
            return _fail("product_type must be 'all', 'generic' or 'branded'.")
        rows = self._run("""
            MATCH (d:Drug)-[h:HAS_INGREDIENT]->(:Ingredient {rxcui:$rx})
            WHERE $ptype = 'all'
               OR ($ptype = 'generic' AND d:ClinicalDrug)
               OR ($ptype = 'branded' AND d:BrandedDrug)
            MATCH (d)-[:HAS_DOSE_FORM]->(f:DoseForm)
            WHERE $form IS NULL OR toLower(f.name) CONTAINS toLower($form)
            WITH d, h, f, COUNT { (d)-[:HAS_INGREDIENT]->() } AS n_ing
            WHERE NOT $single OR n_ing = 1
            RETURN d.rxcui AS rxcui, d.name AS name,
                   CASE WHEN d:ClinicalDrug THEN 'generic' ELSE 'branded' END AS product_type,
                   f.name AS dose_form, h.strength AS strength, n_ing AS ingredient_count
            ORDER BY product_type DESC, n_ing, h.strength_value, name""",
            rx=ing["rxcui"], ptype=product_type, form=dose_form, single=single_ingredient_only)
        return {"ok": True, "ingredient": {"rxcui": ing["rxcui"], "name": ing["name"]},
                "total": len(rows), "products": rows[: max(1, int(limit))],
                "truncated": len(rows) > limit}

    # ------------------------------------------------------------------
    # 4) Substitutes
    # ------------------------------------------------------------------
    def find_substitutes(self, drug_rxcui: str, mode: str = "exact",
                         limit: int = 25) -> dict[str, Any]:
        """Find interchangeable products for a generic or branded product.

        mode="exact": same ingredients, same strengths, same dose form
                      (the generic product and every branded version of it).
        mode="same_ingredients": same set of ingredients, any strength or form.
        Note: this is RxNorm sameness, not an official FDA therapeutic
        equivalence (Orange Book) rating.
        """
        node = self._node(drug_rxcui)
        if node is None:
            return _fail(f"No concept with RxCUI {drug_rxcui}. Use resolve_drug first.")
        if node["kind"] not in ("ClinicalDrug", "BrandedDrug"):
            return _fail(f"'{node['name']}' is a {node['type']}. Substitutes need a specific "
                         "product (with strength and form); use find_products or "
                         "get_drug_info to pick one.")
        rx = node["rxcui"]
        if mode == "exact":
            rows = self._run("""
                MATCH (d:Drug {rxcui:$rx})
                OPTIONAL MATCH (d)-[:BRANDED_VERSION_OF]->(g0:ClinicalDrug)
                WITH coalesce(g0, d) AS g
                OPTIONAL MATCH (b:BrandedDrug)-[:BRANDED_VERSION_OF]->(g)
                WITH g, collect(b) AS brands
                UNWIND [g] + brands AS s
                WITH s WHERE s.rxcui <> $rx
                RETURN s.rxcui AS rxcui, s.name AS name,
                       CASE WHEN s:ClinicalDrug THEN 'generic' ELSE 'branded' END AS product_type
                ORDER BY product_type DESC, name""", rx=rx)
        elif mode == "same_ingredients":
            rows = self._run("""
                MATCH (d:Drug {rxcui:$rx})-[:HAS_INGREDIENT]->(i:Ingredient)
                WITH d, collect(i.rxcui) AS target
                MATCH (s:Drug)-[:HAS_INGREDIENT]->(:Ingredient {rxcui: target[0]})
                WHERE s <> d
                MATCH (s)-[:HAS_INGREDIENT]->(j:Ingredient)
                WITH target, s, collect(j.rxcui) AS ings
                WHERE size(ings) = size(target) AND all(x IN target WHERE x IN ings)
                MATCH (s)-[:HAS_DOSE_FORM]->(f:DoseForm)
                RETURN s.rxcui AS rxcui, s.name AS name, f.name AS dose_form,
                       CASE WHEN s:ClinicalDrug THEN 'generic' ELSE 'branded' END AS product_type
                ORDER BY product_type DESC, name""", rx=rx)
        else:
            return _fail("mode must be 'exact' or 'same_ingredients'.")
        return {"ok": True, "product": {"rxcui": rx, "name": node["name"]}, "mode": mode,
                "ingredients": self._ingredients_of(rx), "total": len(rows),
                "substitutes": rows[: max(1, int(limit))], "truncated": len(rows) > limit,
                "note": "Same RxNorm ingredients/strength/form; not an FDA equivalence rating."}

    # ------------------------------------------------------------------
    # 5) Strengths
    # ------------------------------------------------------------------
    def get_strengths(self, ingredient_rxcui: str) -> dict[str, Any]:
        """Strengths available for single-ingredient generic products, by dose form."""
        ing, err = self._as_ingredient(ingredient_rxcui)
        if err:
            return _fail(err)
        rows = self._run("""
            MATCH (d:ClinicalDrug)-[h:HAS_INGREDIENT]->(:Ingredient {rxcui:$rx})
            WHERE COUNT { (d)-[:HAS_INGREDIENT]->() } = 1
            MATCH (d)-[:HAS_DOSE_FORM]->(f:DoseForm)
            WITH f.name AS dose_form, h ORDER BY h.strength_value
            RETURN dose_form, collect(DISTINCT h.strength) AS strengths
            ORDER BY dose_form""", rx=ing["rxcui"])
        return {"ok": True, "ingredient": {"rxcui": ing["rxcui"], "name": ing["name"]},
                "by_dose_form": rows,
                "note": "Single-ingredient generic products only; combination products excluded."}

    # ------------------------------------------------------------------
    # 6) Brands of an ingredient
    # ------------------------------------------------------------------
    def get_brands(self, ingredient_rxcui: str) -> dict[str, Any]:
        """Brand names that contain an ingredient, alone or in combination."""
        ing, err = self._as_ingredient(ingredient_rxcui)
        if err:
            return _fail(err)
        rows = self._run("""
            MATCH (b:Brand)-[:BRAND_OF]->(:Ingredient {rxcui:$rx})
            MATCH (b)-[:BRAND_OF]->(i:Ingredient)
            WITH b, collect(i.name) AS ings
            RETURN b.rxcui AS rxcui, b.name AS name, ings AS ingredients,
                   size(ings) > 1 AS combination
            ORDER BY combination, name""", rx=ing["rxcui"])
        return {"ok": True, "ingredient": {"rxcui": ing["rxcui"], "name": ing["name"]},
                "brands": rows}

    # ------------------------------------------------------------------
    # 7) Ingredients it is combined with
    # ------------------------------------------------------------------
    def get_combination_partners(self, ingredient_rxcui: str, limit: int = 20) -> dict[str, Any]:
        """Other ingredients that appear together with this one in generic products."""
        ing, err = self._as_ingredient(ingredient_rxcui)
        if err:
            return _fail(err)
        rows = self._run("""
            MATCH (d:ClinicalDrug)-[:HAS_INGREDIENT]->(:Ingredient {rxcui:$rx})
            MATCH (d)-[:HAS_INGREDIENT]->(o:Ingredient) WHERE o.rxcui <> $rx
            RETURN o.rxcui AS rxcui, o.name AS name, count(DISTINCT d) AS product_count
            ORDER BY product_count DESC, name LIMIT $limit""",
            rx=ing["rxcui"], limit=int(limit))
        return {"ok": True, "ingredient": {"rxcui": ing["rxcui"], "name": ing["name"]},
                "partners": rows,
                "note": "product_count counts generic (non-branded) combination products."}


# ======================================================================
# MED-RT: drug classes and drug-condition relationships
# (added by kg/build_medrt_csvs.py; see MED-RT notes in the tool docstrings)
# ======================================================================
MEDRT_NOTE = ("From MED-RT (VA/NLM reference terminology). 'may treat' / 'may prevent' are "
              "reference links, not a complete or official list of FDA-approved uses; "
              "'contraindicated with' lists conditions, not drug-drug interactions.")
CLASS_TYPE_LABEL = {"EPC": "FDA established pharmacologic class", "MoA": "mechanism of action",
                    "PE": "physiologic effect", "TC": "therapeutic category"}


def _lucene(text: str) -> str:
    parts = []
    for tok in re.findall(r"[a-z0-9.%/-]+", _norm(text)):
        tok = _LUCENE_SPECIAL.sub(r"\\\1", tok)
        parts.append(f"{tok}~" if tok.isalpha() and len(tok) >= 5 else tok)
    return " ".join(parts)


def _find_named(graph: "DrugGraph", label: str, text: str, limit: int = 5) -> list[dict]:
    """Exact (case-insensitive) name/synonym match first, then typo-tolerant search."""
    t = _norm(text)
    exact = graph._run(f"""
        MATCH (n:{label})
        WHERE n.name_lower = $t OR $t IN coalesce(n.names_lower, [])
        RETURN n AS node, 1.0 AS score LIMIT $limit""", t=t, limit=limit)
    if exact:
        return [{**r["node"], "match": "exact"} for r in exact]
    q = _lucene(text)
    if not q:
        return []
    rows = graph._run(f"""
        CALL db.index.fulltext.queryNodes('class_condition_names', $q) YIELD node, score
        WHERE node:{label}
        RETURN node, score LIMIT $limit""", q=q, limit=limit)
    return [{**r["node"], "match": "fuzzy"} for r in rows]


def _get_drug_classes(self, ingredient_rxcui: str) -> dict[str, Any]:
    """FDA pharmacologic class, mechanism of action, therapeutic category and physiologic
    effects of an ingredient (MED-RT)."""
    ing, err = self._as_ingredient(ingredient_rxcui)
    if err:
        return _fail(err)
    rows = self._run("""
        MATCH (:Ingredient {rxcui:$rx})-[r:IN_CLASS]->(c:DrugClass)
        RETURN c.nui AS nui, c.display_name AS name, c.class_type AS class_type,
               r.source AS source ORDER BY class_type, name""", rx=ing["rxcui"])
    out: dict[str, Any] = {"ok": True, "ingredient": {"rxcui": ing["rxcui"], "name": ing["name"]}}
    for key, ct in [("fda_class", "EPC"), ("mechanism_of_action", "MoA"),
                    ("therapeutic_category", "TC"), ("physiologic_effects", "PE")]:
        items = [{"nui": r["nui"], "name": r["name"]} for r in rows if r["class_type"] == ct]
        out[key] = items[:15]
    if not rows:
        out["note"] = "MED-RT has no class information for this ingredient."
    else:
        out["note"] = "From MED-RT; the FDA class (EPC) comes from FDA structured product labels."
    return out


def _find_drugs_in_class(self, class_name: str, limit: int = 50) -> dict[str, Any]:
    """Ingredients in a drug class, e.g. 'ACE inhibitor', 'statin', 'NSAID', 'Biguanide'.
    Prefers the FDA class (EPC); includes narrower subclasses."""
    found = _find_named(self, "DrugClass", class_name, limit=10)
    if not found:
        return _fail(f"No drug class found matching '{class_name}'.")
    rank = {"EPC": 0, "MoA": 1, "TC": 2, "PE": 3}
    found.sort(key=lambda c: (c["match"] != "exact", rank.get(c["class_type"], 9)))
    best = found[0]
    rows = self._run("""
        MATCH (c:DrugClass {nui:$nui})<-[:SUBCLASS_OF*0..3]-(sub:DrugClass)<-[:IN_CLASS]-(i:Ingredient)
        RETURN DISTINCT i.rxcui AS rxcui, i.name AS name ORDER BY name""", nui=best["nui"])
    return {"ok": True,
            "drug_class": {"nui": best["nui"], "name": best["display_name"],
                           "class_type": CLASS_TYPE_LABEL.get(best["class_type"], best["class_type"]),
                           "match": best["match"]},
            "other_matching_classes": [{"nui": c["nui"], "name": c["display_name"],
                                        "class_type": CLASS_TYPE_LABEL.get(c["class_type"])}
                                       for c in found[1:5]],
            "total": len(rows), "ingredients": rows[: max(1, int(limit))],
            "truncated": len(rows) > limit, "note": "From MED-RT."}


def _get_conditions(self, ingredient_rxcui: str) -> dict[str, Any]:
    """Conditions an ingredient may treat or prevent, and conditions it is
    contraindicated with, according to MED-RT."""
    ing, err = self._as_ingredient(ingredient_rxcui)
    if err:
        return _fail(err)
    rows = self._run("""
        MATCH (:Ingredient {rxcui:$rx})-[r:MAY_TREAT|MAY_PREVENT|CONTRAINDICATED_WITH]->(c:Condition)
        RETURN type(r) AS rel, c.mesh_id AS mesh_id, c.name AS name ORDER BY name""",
        rx=ing["rxcui"])
    group = lambda rel: [{"mesh_id": r["mesh_id"], "name": r["name"]} for r in rows if r["rel"] == rel]
    return {"ok": True, "ingredient": {"rxcui": ing["rxcui"], "name": ing["name"]},
            "may_treat": group("MAY_TREAT"), "may_prevent": group("MAY_PREVENT"),
            "contraindicated_with": group("CONTRAINDICATED_WITH"), "note": MEDRT_NOTE}


def _find_drugs_for_condition(self, condition: str, relation: str = "may_treat",
                              limit: int = 50) -> dict[str, Any]:
    """Ingredients that MED-RT links to a condition. relation: 'may_treat',
    'may_prevent' or 'contraindicated_with'."""
    rel = {"may_treat": "MAY_TREAT", "may_prevent": "MAY_PREVENT",
           "contraindicated_with": "CONTRAINDICATED_WITH"}.get(relation)
    if not rel:
        return _fail("relation must be 'may_treat', 'may_prevent' or 'contraindicated_with'.")
    found = _find_named(self, "Condition", condition, limit=5)
    if not found:
        return _fail(f"No condition found matching '{condition}'. Try the medical name "
                     "(e.g. 'Hypertension' rather than 'high blood pressure').")
    best = found[0]
    rows = self._run(f"""
        MATCH (i:Ingredient)-[:{rel}]->(:Condition {{mesh_id:$m}})
        RETURN i.rxcui AS rxcui, i.name AS name ORDER BY name""", m=best["mesh_id"])
    return {"ok": True, "condition": {"mesh_id": best["mesh_id"], "name": best["name"],
                                      "match": best["match"]},
            "other_matching_conditions": [{"mesh_id": c["mesh_id"], "name": c["name"]}
                                          for c in found[1:5]],
            "relation": relation, "total": len(rows), "ingredients": rows[: max(1, int(limit))],
            "truncated": len(rows) > limit, "note": MEDRT_NOTE}


DrugGraph.get_drug_classes = _get_drug_classes
DrugGraph.find_drugs_in_class = _find_drugs_in_class
DrugGraph.get_conditions = _get_conditions
DrugGraph.find_drugs_for_condition = _find_drugs_for_condition


def _ingredient_set(self, rxcui: str) -> dict[str, Any]:
    """The active ingredients behind any concept (ingredient, salt form, brand, product)."""
    node = self._node(rxcui)
    if node is None:
        return _fail(f"No concept with RxCUI {rxcui}. Use resolve_drug first.")
    kind, rx = node["kind"], node["rxcui"]
    if kind in ("Ingredient", "PreciseIngredient"):
        ing, err = self._as_ingredient(rx)
        rows = [{"rxcui": ing["rxcui"], "name": ing["name"]}] if ing else []
    elif kind == "Brand":
        rows = self._run("""MATCH (:Brand {rxcui:$rx})-[:BRAND_OF]->(i:Ingredient)
                            RETURN i.rxcui AS rxcui, i.name AS name ORDER BY name""", rx=rx)
    elif kind in ("ClinicalDrug", "BrandedDrug"):
        rows = [{"rxcui": r["rxcui"], "name": r["name"]} for r in self._ingredients_of(rx)]
    else:
        return _fail(f"'{node['name']}' is a {node['type']}; pick a specific product or ingredient.")
    if not rows:
        return _fail(f"No ingredients found for '{node['name']}'.")
    brand = None
    if kind == "Brand":
        brand = rx
    elif kind == "BrandedDrug":
        b = self._run("MATCH (:BrandedDrug {rxcui:$rx})-[:HAS_BRAND]->(b:Brand) "
                      "RETURN b.rxcui AS rxcui LIMIT 1", rx=rx)
        brand = b[0]["rxcui"] if b else None
    return {"ok": True, "rxcui": rx, "name": node["name"], "kind": kind,
            "brand_rxcui": brand, "ingredients": rows}


DrugGraph.ingredient_set = _ingredient_set
