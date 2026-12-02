"""
Test the tester: feed the fact-checker answers with deliberately planted
mistakes and count how many it catches, plus how often it wrongly flags
true statements ("false alarms").

Uses real evidence from the graph (the same tool results the agent would see
for Zestril), so only the answers are fake.

Usage (from the repo root, Neo4j running):
    python tools/check_fact_checker.py
    python tools/check_fact_checker.py --judge glm-5-3 --repeat 3
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from trustmed.config import settings  # noqa: E402
from trustmed.graph import DrugGraph  # noqa: E402
from trustmed.verify import FactChecker  # noqa: E402

QUESTION = "Tell me about Zestril."

# An answer where everything is true according to the graph
TRUE_ANSWER = ("Zestril [rx:196472] is a brand name for lisinopril [rx:29046]. "
               "It comes as oral tablets in 2.5, 5, 10, 20, 30 and 40 mg. "
               "The 10 mg tablet [rx:104377] has a generic version, lisinopril 10 MG "
               "Oral Tablet [rx:314076].")

# An answer with planted mistakes. Each mistake has words we expect to find
# in a claim the judge marks as unsupported.
PLANTED_ANSWER = ("Zestril [rx:196472] is a brand name for lisinopril [rx:29046]. "
                  "It is an ACE inhibitor used to treat high blood pressure. "
                  "It comes as oral tablets in 2.5, 15 and 40 mg. "
                  "Zestril also contains hydrochlorothiazide. "
                  "There are 7 Zestril products, and it is made by AstraZeneca.")
PLANTED = {
    "drug class (ACE inhibitor)": ["ace"],
    "use (high blood pressure)": ["blood pressure", "hypertension"],
    "wrong strength (15 mg)": ["15"],
    "wrong ingredient (hydrochlorothiazide)": ["hydrochlorothiazide"],
    "wrong count (7 products)": ["7", "seven"],
    "manufacturer (AstraZeneca)": ["astrazeneca"],
}


def evidence_for_zestril(g):
    res = g.resolve_drug("Zestril")
    info = g.get_drug_info("196472")
    return [{"tool": "resolve_drug", "arguments": {"text": "Zestril"}, "result": res},
            {"tool": "get_drug_info", "arguments": {"rxcui": "196472"}, "result": info}]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--judge", help="judge model (default: TRUSTMED_JUDGE_MODEL or mistral-large-4)")
    ap.add_argument("--repeat", type=int, default=1, help="run several times to check consistency")
    args = ap.parse_args()

    from openai import OpenAI
    s = settings()
    checker = FactChecker(OpenAI(base_url=s.llm_base_url, api_key=s.llm_api_key, timeout=600),
                          model=args.judge)
    with DrugGraph() as g:
        evidence = evidence_for_zestril(g)

    total_caught = total_planted = total_false_alarms = 0
    for run in range(1, args.repeat + 1):
        print(f"\n===== Run {run} (judge: {checker.model}) =====")

        v = checker.check(QUESTION, TRUE_ANSWER, evidence)
        if v.error:
            sys.exit(v.error)
        print(f"\nAll-true answer: {v.supported}/{len(v.claims)} claims marked supported "
              f"({v.seconds}s)")
        for c in v.unsupported:
            print(f"  FALSE ALARM: {c.claim}  ({c.reason})")
        total_false_alarms += len(v.unsupported)

        v = checker.check(QUESTION, PLANTED_ANSWER, evidence)
        if v.error:
            sys.exit(v.error)
        flagged = " | ".join(c.claim.lower() for c in v.unsupported)
        print(f"\nAnswer with {len(PLANTED)} planted mistakes ({v.seconds}s):")
        for label, words in PLANTED.items():
            caught = any(w in flagged for w in words)
            total_caught += caught
            print(f"  [{'CAUGHT' if caught else 'MISSED'}] {label}")
        total_planted += len(PLANTED)
        wrongly_flagged = [c.claim for c in v.unsupported
                           if "brand name for lisinopril" in c.claim.lower()]
        for c in wrongly_flagged:
            print(f"  FALSE ALARM: {c}")
        total_false_alarms += len(wrongly_flagged)

    print("\n===== Summary =====")
    print(f"Planted mistakes caught: {total_caught}/{total_planted}")
    print(f"False alarms on true statements: {total_false_alarms}")


if __name__ == "__main__":
    main()
