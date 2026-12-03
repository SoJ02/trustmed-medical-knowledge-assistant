"""
Tests for the MED-RT tools (drug classes, conditions) against the real graph.
Expected answers were worked out from the MED-RT CSVs (2026.11.02 release).
Skipped if Neo4j isn't reachable or MED-RT hasn't been loaded.

Run:  pytest -v tests/test_medrt.py
"""
import pytest

from trustmed.graph import DrugGraph

LISINOPRIL, METFORMIN, IBUPROFEN = "29046", "6809", "5640"
STATINS = ["atorvastatin", "fluvastatin", "lovastatin", "pitavastatin", "pravastatin",
           "rosuvastatin", "simvastatin"]


@pytest.fixture(scope="module")
def g():
    graph = DrugGraph()
    try:
        graph.driver.verify_connectivity()
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"Neo4j not reachable: {e}")
    if not graph._run("MATCH (c:DrugClass) RETURN c LIMIT 1"):
        pytest.skip("MED-RT not loaded (run kg/build_medrt_csvs.py and kg/load_graph.py --wipe)")
    yield graph
    graph.close()


def test_fda_class_via_salt_form(g):
    # MED-RT attaches the FDA class to "lisinopril anhydrous"; we follow it to lisinopril
    r = g.get_drug_classes(LISINOPRIL)
    assert [c["name"] for c in r["fda_class"]] == ["Angiotensin Converting Enzyme Inhibitor"]
    assert any(c["name"] == "Angiotensin-converting Enzyme Inhibitors" for c in r["mechanism_of_action"])


def test_class_members_by_nickname(g):
    r = g.find_drugs_in_class("statin")
    assert r["drug_class"]["name"] == "HMG-CoA Reductase Inhibitor"
    assert [i["name"] for i in r["ingredients"]] == STATINS


def test_class_by_medrt_synonym(g):
    r = g.find_drugs_in_class("NSAID")
    assert r["drug_class"]["name"] == "Nonsteroidal Anti-inflammatory Drug"
    assert "ibuprofen" in [i["name"] for i in r["ingredients"]]


def test_class_typo(g):
    r = g.find_drugs_in_class("Biguanid")
    assert r["ok"] and "metformin" in [i["name"] for i in r["ingredients"]]


def test_conditions(g):
    r = g.get_conditions(METFORMIN)
    assert [c["name"] for c in r["may_treat"]] == ["Diabetes Mellitus, Type 2"]
    assert {"Kidney Failure", "Liver Diseases"} <= {c["name"] for c in r["contraindicated_with"]}
    assert "not a complete or official list" in r["note"]


def test_drugs_for_condition(g):
    r = g.find_drugs_for_condition("hypertension", limit=200)
    assert r["condition"]["name"] == "Hypertension" and r["total"] == 71
    assert "lisinopril" in [i["name"] for i in r["ingredients"]]


def test_unknown_class_and_condition(g):
    assert g.find_drugs_in_class("zzzz qqqq")["ok"] is False
    assert g.find_drugs_for_condition("zzzz qqqq")["ok"] is False


def test_brand_is_rejected_with_hint(g):
    assert g.get_drug_classes("196472")["ok"] is False   # Zestril is a brand, not an ingredient
