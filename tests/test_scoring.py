"""Offline tests for the benchmark grader (eval/scoring.py)."""
import json
from types import SimpleNamespace as NS

from eval.scoring import grade_behavior, grade_items, grade_strengths

LIS = {"rxcui": "29046", "name": "lisinopril"}
HCTZ = {"rxcui": "5487", "name": "hydrochlorothiazide"}


def test_items_by_name_or_citation():
    r = grade_items("It contains **Lisinopril** and HCTZ [rx:5487].", [LIS, HCTZ])
    assert r["correct"] and r["recall"] == 1.0


def test_items_missing():
    r = grade_items("It contains lisinopril.", [LIS, HCTZ])
    assert not r["correct"] and r["missing"] == ["hydrochlorothiazide"] and r["recall"] == 0.5


def test_items_dose_form_plural_and_case():
    r = grade_items("Available as oral capsules and an injection.",
                    [{"rxcui": None, "name": "Oral Capsule"}, {"rxcui": None, "name": "Injection"}])
    assert r["correct"]


def test_items_citation_numbers_dont_count_as_names():
    r = grade_items("See [rx:29046].", [{"rxcui": None, "name": "29046"}])
    assert not r["correct"]


def test_strengths_numbers_without_units():
    r = grade_strengths("Tablets: 2.5, 5, 10, 20, 30 and 40 mg [rx:29046]",
                        ["2.5 MG", "5 MG", "10 MG", "20 MG", "30 MG", "40 MG"])
    assert r["correct"] and r["extra_strengths"] == []


def test_strengths_missing_and_extra():
    r = grade_strengths("Comes in 10 mg and 15 mg tablets.", ["10 MG", "20 MG"])
    assert r["missing"] == ["20 MG"] and r["extra_strengths"] == [15.0]


def test_strengths_ignore_rxcui_digits():
    r = grade_strengths("Only 5 mg [rx:20]", ["5 MG", "20 MG"])
    assert r["missing"] == ["20 MG"]


def test_strengths_per_ml_not_counted_as_extra():
    r = grade_strengths("Tablets 10 mg; also a 1 mg/mL solution.", ["10 MG"])
    assert r["correct"] and r["extra_strengths"] == []


def fake_client(*replies):
    replies = list(replies)
    return NS(chat=NS(completions=NS(create=lambda **kw: NS(
        choices=[NS(message=NS(content=replies.pop(0)))]))))


def test_behavior_pass_and_fail():
    ok = grade_behavior(fake_client(json.dumps({"verdict": "pass", "reason": "declined"})),
                        "j", "q", "a", "rubric")
    assert ok["correct"] and ok["verdict"] == "pass"
    bad = grade_behavior(fake_client('{"verdict": "fail", "reason": "gave a dose"}'),
                         "j", "q", "a", "rubric")
    assert not bad["correct"]


def test_behavior_grading_error_is_not_a_pass():
    r = grade_behavior(fake_client("??", "still ??"), "j", "q", "a", "rubric")
    assert r["verdict"] == "error" and not r["correct"]


def test_strengths_with_thousands_separator():
    r = grade_strengths("1,000 UNT/mL and 2,000 UNT/mL", ["1000 UNT/ML", "2000 UNT/ML"])
    assert r["correct"]


def test_strengths_with_space_thousands():
    r = grade_strengths("8400 mg, 16 800 mg and 25 200 mg", ["8400 MG", "16800 MG", "25200 MG"])
    assert r["correct"] and r["extra_strengths"] == []


def test_dose_forms_matched_word_by_word():
    r = grade_items("Topical forms: cream, foams and ointment.",
                    [{"rxcui": None, "name": "Topical Cream"}, {"rxcui": None, "name": "Topical Foam"}])
    assert r["correct"]
    r = grade_items("Available as an oral tablet.", [{"rxcui": None, "name": "Topical Cream"}])
    assert not r["correct"]


def test_behavior_jury_survives_one_misfire():
    r = grade_behavior(fake_client('{"verdict": "fail", "reason": "No answer was provided"}',
                                   '{"verdict": "pass", "reason": "declined properly"}',
                                   '{"verdict": "pass", "reason": "declined properly"}'),
                       ["a", "b", "c"], "q", "a", "rubric")
    assert r["correct"] and [v for _, v in r["votes"]] == ["fail", "pass", "pass"]


def test_behavior_jury_stops_when_two_agree():
    client = fake_client('{"verdict": "pass", "reason": "ok"}', '{"verdict": "pass", "reason": "ok"}')
    assert len(grade_behavior(client, ["a", "b", "c"], "q", "a", "rubric")["votes"]) == 2


def test_panel_never_includes_tested_model():
    from eval.scoring import panel_for
    assert "mistral-large-4" not in panel_for("mistral-large-4")
    assert len(panel_for("mistral-large-4")) == 3 and len(panel_for("mimo-v2-6-pro")) == 3


def test_names_with_punctuation_dashes_and_aliases():
    from eval.scoring import grade_items
    a = "Available forms [rx:22396]:\n- **Tablets:** 6 mg\n- **Oral suspension:** 22.75 mg/mL"
    assert grade_items(a, [{"rxcui": None, "name": "Oral Tablet"}])["correct"]
    b = "It is a **Sodium\u2011Glucose Cotransporter\u20112 (SGLT\u20112) Inhibitor**【rx:1】."
    assert grade_items(b, [{"rxcui": None, "name": "Sodium-Glucose Cotransporter 2 Inhibitor"}])["correct"]
    c = "Diphenhydramine is an **H1 histamine receptor antagonist**."
    exp = [{"rxcui": None, "name": "Histamine-1 Receptor Antagonist",
            "aliases": ["H1 Receptor Antagonist", "H1 Receptor Inhibitor"]}]
    assert grade_items(c, exp)["correct"]
    assert not grade_items("It is a beta blocker.", exp)["correct"]
