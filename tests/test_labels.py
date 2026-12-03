"""
Offline tests for FDA label search (trustmed/labels.py) and how the agent,
web server and citations handle label facts. Uses a tiny hand-made label
database, so no openFDA download or Neo4j is needed.
"""
import sqlite3

import pytest

from tests.test_agent_loop import FakeClient, FakeGraph, message, tool_call
from trustmed.agent import TrustMedAgent, build_system_prompt
from trustmed.labels import SCHEMA, LabelIndex, guess_sections, search_drug_label

LISINOPRIL, HCTZ, IBUPROFEN = "29046", "5487", "5640"
RX_SET = "aaaaaaaa-1111-2222-3333-444444444444"
COMBO_SET = "bbbbbbbb-1111-2222-3333-444444444444"
OTC_SET = "cccccccc-1111-2222-3333-444444444444"
IBU_RX_SET = "dddddddd-1111-2222-3333-444444444444"
QBRELIS_SET = "ffffffff-1111-2222-3333-444444444444"


@pytest.fixture
def index(tmp_path):
    path = tmp_path / "labels.sqlite"
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    labels = [  # key, set_id, kind, title, manufacturer, application, date, ingredient set
        ("L1", RX_SET, "rx", "Zestril", "Almatica", "NDA019777", "20250101", LISINOPRIL),
        ("L2", COMBO_SET, "rx", "Zestoretic", "Almatica", "NDA019888", "20240101",
         f"{HCTZ},{LISINOPRIL}"),  # sorted as numbers, like the builder
        ("L3", OTC_SET, "otc", "Advil", "Haleon", "NDA018989", "20250601", IBUPROFEN),
        ("L4", IBU_RX_SET, "rx", "Ibuprofen 800", "Generic Co", "ANDA070000", "20230101", IBUPROFEN),
    ]
    for key, sid, kind, title, mfr, app, date, ings in labels:
        db.execute("INSERT INTO labels VALUES (?,?,?,?,?,?,?,?,?)",
                   (key, sid, kind, title, title, "", mfr, app, date))
        db.execute("INSERT INTO label_ingredient_sets VALUES (?,?,?,?)", (key, ings, kind, ""))
    # brand-specific choices: Qbrelis has its own label; Zestril's label is also the
    # representative lisinopril label above
    db.execute("INSERT INTO labels VALUES (?,?,?,?,?,?,?,?,?)",
               ("L5", QBRELIS_SET, "rx", "Qbrelis", "Qbrelis", "", "Azurity", "NDA208401",
                "20260101"))
    db.execute("INSERT INTO label_ingredient_sets VALUES (?,?,?,?)",
               ("L5", LISINOPRIL, "rx", "1652070"))
    db.execute("INSERT INTO label_ingredient_sets VALUES (?,?,?,?)",
               ("L1", LISINOPRIL, "rx", "196472"))
    passages = [
        ("L1", "adverse_reactions", "Adverse reactions (side effects)",
         "The most common adverse reactions were headache, dizziness and cough."),
        ("L1", "boxed_warning", "Boxed warning",
         "WARNING: FETAL TOXICITY. When pregnancy is detected, discontinue Zestril as soon as possible."),
        ("L1", "dosage_and_administration", "Dosage and administration",
         "Hypertension: the recommended initial dose is 10 mg once a day."),
        ("L1", "drug_interactions", "Drug interactions",
         "Potassium supplements may increase serum potassium."),
        ("L3", "warnings", "Warnings", "Stomach bleeding warning: chance is higher if you have 3 or more alcoholic drinks every day."),
        ("L4", "warnings_and_cautions", "Warnings and precautions", "Cardiovascular thrombotic events."),
    ]
    for key, sec, title, text in passages:
        db.execute("INSERT INTO label_sections VALUES (?,?,?,?)", (key, sec, title, len(text)))
        db.execute("INSERT INTO passages VALUES (?,?,?,?)", (text, key, sec, 0))
    db.execute("INSERT INTO label_sections VALUES ('L5','adverse_reactions','Adverse reactions',40)")
    db.execute("INSERT INTO passages VALUES ('Qbrelis oral solution: headache, dizziness.','L5',"
               "'adverse_reactions',0)")
    db.execute("INSERT INTO info VALUES ('labels', '4')")
    db.commit()
    db.close()
    return LabelIndex(path)


class LabelGraph(FakeGraph):
    SETS = {"196472": ("Zestril", [LISINOPRIL]), LISINOPRIL: ("lisinopril", [LISINOPRIL]),
            "1652070": ("Qbrelis", [LISINOPRIL]),
            "153666": ("Advil", [IBUPROFEN]), "214618": ("Zestoretic", [LISINOPRIL, HCTZ]),
            "999": ("enalapril", ["3827"])}

    def ingredient_set(self, rxcui):
        if rxcui not in self.SETS:
            return {"ok": False, "error": "unknown"}
        name, ings = self.SETS[rxcui]
        brand = None if rxcui in (LISINOPRIL, "999") else rxcui
        return {"ok": True, "rxcui": rxcui, "name": name, "kind": "Brand", "brand_rxcui": brand,
                "ingredients": [{"rxcui": i, "name": i} for i in ings]}


def test_guess_sections():
    assert "adverse_reactions" in guess_sections("What are the side effects of Zestril?")
    assert "drug_interactions" in guess_sections("Can I drink alcohol with it?")
    assert guess_sections("Tell me about Zestril") is None


def test_search_finds_the_right_passage_and_links_dailymed(index):
    r = search_drug_label(LabelGraph(), index, "196472", "What are the side effects?")
    assert r["ok"] and r["label"]["label_id"] == RX_SET
    assert r["label"]["url"].endswith(RX_SET) and r["label"]["effective_date"] == "2025-01-01"
    assert "headache" in r["passages"][0]["text"]
    assert r["passages"][0]["section"] == "Adverse reactions (side effects)"
    assert r["has_boxed_warning"]


def test_word_search_inside_one_label_only(index):
    r = search_drug_label(LabelGraph(), index, LISINOPRIL, "potassium")
    assert [p["section"] for p in r["passages"]] == ["Drug interactions"]
    r = search_drug_label(LabelGraph(), index, LISINOPRIL, "alcohol stomach bleeding")
    assert all("alcohol" not in p["text"] for p in r["passages"])  # that's Advil's label


def test_section_fallback_when_words_do_not_match(index):
    r = search_drug_label(LabelGraph(), index, LISINOPRIL, "how much should be taken",
                          sections=["dosage_and_administration"])
    assert "10 mg once a day" in r["passages"][0]["text"]


def test_prescription_label_preferred_but_otc_selectable(index):
    g = LabelGraph()
    assert search_drug_label(g, index, "153666", "warnings")["label"]["label_id"] == IBU_RX_SET
    r = search_drug_label(g, index, "153666", "alcohol", label_type="otc")
    assert r["label"]["label_id"] == OTC_SET and r["label"]["type"] == "over-the-counter"
    assert "alcoholic" in r["passages"][0]["text"]


def test_combination_uses_its_own_label_and_missing_label_is_explained(index):
    g = LabelGraph()
    assert search_drug_label(g, index, "214618", "warnings")["label"]["label_id"] == COMBO_SET
    r = search_drug_label(g, index, "999", "side effects")
    assert not r["ok"] and "No FDA label" in r["error"]


def test_missing_database_is_reported(tmp_path):
    r = search_drug_label(LabelGraph(), LabelIndex(tmp_path / "nope.sqlite"), LISINOPRIL, "x")
    assert not r["ok"] and "not installed" in r["error"]


def test_prompt_and_tools_depend_on_labels(index, tmp_path):
    assert "search_drug_label" in build_system_prompt(True)
    assert "Never put [rx:...] on a" in build_system_prompt(True)
    assert "[label:" not in build_system_prompt(False)
    assert "does NOT cover side effects" in build_system_prompt(False)
    with_labels = TrustMedAgent(graph=LabelGraph(), client=FakeClient([]), model="m",
                                verify=False, labels=index)
    without = TrustMedAgent(graph=LabelGraph(), client=FakeClient([]), model="m",
                            verify=False, labels=LabelIndex(tmp_path / "nope.sqlite"))
    names = lambda a: [t["function"]["name"] for t in a.tools]  # noqa: E731
    assert "search_drug_label" in names(with_labels)
    assert "search_drug_label" not in names(without)
    assert "FDA drug labels" in with_labels.system_prompt


def test_label_citations_are_checked(index):
    fake = FakeClient([
        message(tool_calls=[tool_call("c1", "search_drug_label",
                                      {"rxcui": "196472", "question": "side effects"})]),
        message(content=f"Common: headache and cough [label:{RX_SET.upper()}]. "
                        "Also rash [label:eeeeeeee-0000-0000-0000-000000000000]."),
    ])
    agent = TrustMedAgent(graph=LabelGraph(), client=fake, model="m", verify=False, labels=index)
    r = agent.ask("What are the side effects of Zestril?")
    assert r.cited_labels == [RX_SET, "eeeeeeee-0000-0000-0000-000000000000"]
    assert r.unsupported_citations == ["label:eeeeeeee-0000-0000-0000-000000000000"]


def test_server_payload_describes_label_citations(index):
    from trustmed import server
    fake = FakeClient([
        message(tool_calls=[tool_call("c1", "search_drug_label",
                                      {"rxcui": "196472", "question": "side effects"})]),
        message(content=f"Headache [label:{RX_SET}]."),
    ])
    graph = LabelGraph()
    graph._node = lambda rx: None
    agent = TrustMedAgent(graph=graph, client=fake, model="m", verify=False, labels=index)
    p = server.payload(agent.ask("side effects of Zestril?"), agent)
    cite = p["citations"][0]
    assert cite["kind"] == "label" and cite["verified"]
    assert cite["name"] == "FDA label: Zestril" and cite["url"].endswith(RX_SET)
    assert "prescription" in cite["type"]


def test_brand_gets_its_own_label_ingredient_gets_the_representative(index):
    g = LabelGraph()
    q = search_drug_label(g, index, "1652070", "side effects")
    assert q["label"]["label_id"] == QBRELIS_SET and q["label_scope"] == "the label of this brand"
    z = search_drug_label(g, index, "196472", "side effects")
    assert z["label"]["label_id"] == RX_SET and z["label_scope"] == "the label of this brand"
    i = search_drug_label(g, index, LISINOPRIL, "side effects")
    assert i["label"]["label_id"] == RX_SET and "representative" in i["label_scope"]


def test_approved_label_beats_unapproved_prescription_label(index):
    import sqlite3
    db = sqlite3.connect(index.path)
    db.execute("INSERT INTO labels VALUES ('L9','99999999-0000-0000-0000-000000000000','rx',"
               "'acetaminophen','','','Some Co','','20260101')")
    db.execute("INSERT INTO label_ingredient_sets VALUES ('L9', ?, 'rx', '')", (IBUPROFEN,))
    db.commit()
    db.close()
    assert search_drug_label(LabelGraph(), index, "153666", "x")["label"]["label_id"] == IBU_RX_SET
    first = index.labels_for([IBUPROFEN])[0]
    assert first["application"].startswith(("NDA", "ANDA", "BLA"))
