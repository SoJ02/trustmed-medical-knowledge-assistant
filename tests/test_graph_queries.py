"""
Tests for the query layer (trustmed/graph.py) against the real Neo4j graph.

The expected answers were worked out independently from the RxNorm CSV files
(November 2026 release), so these tests check the queries, not just that they
run. If Neo4j isn't reachable, every test is skipped instead of failing.

Run from the repo root:
    pytest -v tests/test_graph_queries.py
"""
import pytest

from trustmed.graph import DrugGraph

LISINOPRIL = "29046"
ENALAPRIL = "3827"
ZESTRIL = "196472"
VASERETIC = "175128"
ZESTRIL_10 = "104377"          # lisinopril 10 MG Oral Tablet [Zestril]
LISINOPRIL_10 = "314076"       # lisinopril 10 MG Oral Tablet (generic)
ENALAPRIL_MALEATE = "203123"   # precise ingredient (salt form)


@pytest.fixture(scope="module")
def g():
    graph = DrugGraph()
    try:
        graph.driver.verify_connectivity()
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"Neo4j not reachable: {e}")
    yield graph
    graph.close()


# ---------- name matching ----------
def test_resolve_exact_brand(g):
    r = g.resolve_drug("Zestril")
    top = r["candidates"][0]
    assert (top["rxcui"], top["kind"], top["match"]) == (ZESTRIL, "Brand", "exact")


def test_resolve_is_case_insensitive(g):
    assert g.resolve_drug("LISINOPRIL")["candidates"][0]["rxcui"] == LISINOPRIL


def test_resolve_typo(g):
    top = g.resolve_drug("lisinipril")["candidates"][0]
    assert top["rxcui"] == LISINOPRIL and top["match"] == "fuzzy"
    assert 0.5 < top["confidence"] < 1.0


def test_resolve_synonym(g):
    top = g.resolve_drug("Zestril 10 MG Oral Tablet")["candidates"][0]
    assert top["rxcui"] == ZESTRIL_10 and top["match"] == "synonym"


def test_resolve_salt_form_maps_to_base(g):
    top = g.resolve_drug("enalapril maleate")["candidates"][0]
    assert top["kind"] == "PreciseIngredient"
    assert top["base_ingredient"]["rxcui"] == ENALAPRIL


def test_resolve_nonsense(g):
    assert g.resolve_drug("")["ok"] is False


# ---------- drug info ----------
def test_brand_info_gives_generic_ingredient(g):
    info = g.get_drug_info(ZESTRIL)
    assert [i["name"] for i in info["ingredients"]] == ["lisinopril"]


def test_combination_brand(g):
    info = g.get_drug_info(VASERETIC)
    assert sorted(i["name"] for i in info["ingredients"]) == ["enalapril", "hydrochlorothiazide"]


def test_branded_product_info(g):
    info = g.get_drug_info(ZESTRIL_10)
    assert info["kind"] == "BrandedDrug"
    assert info["brand"]["name"] == "Zestril"
    assert info["generic_version"]["rxcui"] == LISINOPRIL_10
    assert info["dose_form"]["name"] == "Oral Tablet"
    assert info["ingredients"] == [{"rxcui": LISINOPRIL, "name": "lisinopril", "strength": "10 MG"}]


def test_ingredient_info(g):
    info = g.get_drug_info(LISINOPRIL)
    assert {b["name"] for b in info["brands"]} == {"Prinivil", "Qbrelis", "Zestoretic", "Zestril"}


def test_unknown_rxcui(g):
    assert g.get_drug_info("999999999")["ok"] is False


# ---------- products ----------
def test_find_products_counts(g):
    assert g.find_products(LISINOPRIL, limit=100)["total"] == 22
    assert g.find_products(LISINOPRIL, single_ingredient_only=True, limit=100)["total"] == 16
    r = g.find_products(LISINOPRIL, single_ingredient_only=True, product_type="generic")
    assert r["total"] == 7


def test_find_products_dose_form_filter(g):
    r = g.find_products(LISINOPRIL, single_ingredient_only=True, product_type="generic",
                        dose_form="oral solution")
    assert [p["strength"] for p in r["products"]] == ["1 MG/ML"]


def test_find_products_accepts_salt_form(g):
    assert g.find_products(ENALAPRIL_MALEATE)["ingredient"]["rxcui"] == ENALAPRIL


def test_find_products_rejects_brand(g):
    r = g.find_products(ZESTRIL)
    assert r["ok"] is False and "get_drug_info" in r["error"]


# ---------- substitutes ----------
def test_exact_substitutes_for_brand(g):
    r = g.find_substitutes(ZESTRIL_10)
    names = {s["name"] for s in r["substitutes"]}
    assert names == {"lisinopril 10 MG Oral Tablet", "lisinopril 10 MG Oral Tablet [Prinivil]"}


def test_exact_substitutes_for_generic(g):
    r = g.find_substitutes(LISINOPRIL_10)
    assert {s["rxcui"] for s in r["substitutes"]} >= {ZESTRIL_10}
    assert all(s["product_type"] == "branded" for s in r["substitutes"])


def test_same_ingredient_substitutes(g):
    r = g.find_substitutes(ZESTRIL_10, mode="same_ingredients", limit=100)
    assert r["total"] == 15  # 16 single-ingredient lisinopril products minus itself


def test_substitutes_need_a_product(g):
    assert g.find_substitutes(ZESTRIL)["ok"] is False


# ---------- strengths, brands, partners ----------
def test_strengths(g):
    r = g.get_strengths(LISINOPRIL)
    by_form = {row["dose_form"]: row["strengths"] for row in r["by_dose_form"]}
    assert by_form["Oral Tablet"] == ["2.5 MG", "5 MG", "10 MG", "20 MG", "30 MG", "40 MG"]
    assert by_form["Oral Solution"] == ["1 MG/ML"]


def test_brands_split_single_and_combination(g):
    r = g.get_brands(LISINOPRIL)
    combos = {b["name"] for b in r["brands"] if b["combination"]}
    assert combos == {"Zestoretic"}


def test_combination_partners(g):
    r = g.get_combination_partners(LISINOPRIL)
    assert [(p["name"], p["product_count"]) for p in r["partners"]] == [("hydrochlorothiazide", 3)]


def test_graph_info(g):
    assert g.info()["rxnorm_release"] == "2026-11-02"


# ---------- ingredient sets (used to find a drug's FDA label) ----------
def test_ingredient_set_of_brand_product_and_salt(g):
    assert [i["rxcui"] for i in g.ingredient_set(ZESTRIL)["ingredients"]] == [LISINOPRIL]
    assert [i["rxcui"] for i in g.ingredient_set(ZESTRIL_10)["ingredients"]] == [LISINOPRIL]
    assert [i["rxcui"] for i in g.ingredient_set(ENALAPRIL_MALEATE)["ingredients"]] == [ENALAPRIL]
    combo = g.ingredient_set(VASERETIC)["ingredients"]
    assert sorted(i["name"] for i in combo) == ["enalapril", "hydrochlorothiazide"]
    assert not g.ingredient_set("0")["ok"]
