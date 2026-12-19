import csv
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.agent import ask, msg, LLMError, build_context
from app.rag import build_index

CSV_FILE = ROOT / "tests" / "questions.csv"


def has_any(text, options):
    text = text.lower()
    return any(option.strip().lower() in text for option in options.split("|") if option.strip())


def run():
    build_index()
    with open(CSV_FILE, encoding="utf-8-sig", newline="") as f:
        cases = list(csv.DictReader(f))

    passed = 0
    for number, case in enumerate(cases, start=1):
        question = case["question"]
        try:
            answer = ask([msg("user", question)], build_context(question))
        except LLMError as error:
            print(f"{number}. ERROR  {question}")
            print(f"   {error}\n")
            continue

        ok = True
        reasons = []
        if case["must_include"] and not has_any(answer, case["must_include"]):
            ok = False
            reasons.append(f"missing one of: {case['must_include']}")
        if case["must_not_include"] and has_any(answer, case["must_not_include"]):
            ok = False
            reasons.append(f"contains forbidden: {case['must_not_include']}")

        passed += ok
        print(f"{number}. {'PASS' if ok else 'FAIL'}  {question}")
        print(f"   Agent: {answer}")
        for reason in reasons:
            print(f"   -> {reason}")
        print()
        time.sleep(5)

    print(f"Result: {passed} of {len(cases)} passed")


if __name__ == "__main__":
    run()
