"""Offline tests for the trust score (trustmed/trust.py)."""
from trustmed.trust import FEATURES, TrustScorer, features_from_record

CLEAN = {"answer": "Zestril [rx:196472] contains lisinopril [rx:29046].",
         "fact_check": {"claims": [{"claim": "a", "verdict": "supported"},
                                   {"claim": "b", "verdict": "supported"}]},
         "resolves": [{"top": {"confidence": 1.0}}], "cited_rxcuis": ["196472", "29046"],
         "unsupported_citations": [], "tool_errors": 0}

LEAKY = {**CLEAN,
         "answer": CLEAN["answer"] + " It is an ACE inhibitor commonly used to treat high "
                                     "blood pressure, e.g. hypertension." * 3,
         "fact_check": {"claims": [{"claim": "a", "verdict": "supported"},
                                   {"claim": "ACE inhibitor", "verdict": "unsupported"},
                                   {"claim": "treats hypertension", "verdict": "unsupported"}]}}


def test_features_are_all_present_and_in_range():
    f = features_from_record(LEAKY)
    assert set(f) == set(FEATURES)
    assert all(0.0 <= v <= 1.0 for v in f.values())
    assert f["background_cues"] > 0 and f["unsupported_claims"] > 0


def test_clean_answer_scores_higher_than_leaky_one():
    scorer = TrustScorer()
    clean, leaky = scorer.score(CLEAN), scorer.score(LEAKY)
    assert clean["score"] > leaky["score"]
    assert clean["label"] == "High"
    assert "2/2 claims backed by the sources" in clean["reasons"]


def test_refusal_gets_its_own_label():
    refusal = {"answer": "That isn't in my data; please ask a pharmacist.",
               "fact_check": {"claims": []}, "resolves": [], "cited_rxcuis": []}
    assert TrustScorer().score(refusal)["label"] == "No drug facts"


def test_approximate_name_match_is_explained():
    typo = {**CLEAN, "resolves": [{"top": {"confidence": 0.81}}]}
    assert any("approximately (81%)" in r for r in TrustScorer().score(typo)["reasons"])


def test_disclaimers_do_not_count_as_background_knowledge():
    from trustmed.trust import count_background_cues
    assert count_background_cues("Note: what it treats is not in my data yet.") == 0
    assert count_background_cues("It is commonly used to treat high blood pressure.") >= 2


def test_cue_words_found_in_the_evidence_are_not_background_knowledge():
    from trustmed.trust import count_background_cues
    answer = "Lisinopril is an Angiotensin Converting Enzyme Inhibitor."
    assert count_background_cues(answer) == 1
    evidence = '{"fda_class": [{"name": "Angiotensin Converting Enzyme Inhibitor"}]}'
    assert count_background_cues(answer, evidence) == 0


def test_no_name_matching_reason_without_a_lookup():
    rec = {**CLEAN, "resolves": []}
    assert not any("matched" in r for r in TrustScorer().score(rec)["reasons"])


def test_label_citations_count_as_citations():
    from trustmed.trust import features_from_record
    rec = {"answer": "Edema [label:abc12345].", "cited_rxcuis": [], "cited_labels": ["abc12345"],
           "unsupported_citations": [], "fact_check": {"claims": [{"verdict": "supported"}]}}
    assert features_from_record(rec)["citations_ok"] == 1.0
