"""How often does the classifier pick the right category?   python -m evals.run_evals

Uses fake emails only. Run it after changing the model or the prompts, and write the score in docs/log.md.
"""

import json
import time
from collections import Counter
from pathlib import Path

from agent import llm
from agent.config import MODEL, get_account

CASES = json.loads((Path(__file__).parent / "cases.json").read_text(encoding="utf-8"))


def main():
    print(f"Model: {MODEL}  |  {len(CASES)} cases\n")
    right, misses, per = 0, [], Counter()
    start = time.time()
    for i, case in enumerate(CASES, 1):
        got = llm.classify(get_account(case["account"]), case["email"]).category
        ok = got == case["expected"]
        right += ok
        per[(case["account"], ok)] += 1
        print(f"{i:>2}. {'OK  ' if ok else 'MISS'} [{case['account']}] expected {case['expected']:<16} got {got}")
        if not ok:
            misses.append((case, got))
    secs = time.time() - start
    print(f"\nAccuracy: {right}/{len(CASES)} = {right / len(CASES):.0%}   ({secs / len(CASES):.1f} s per email)")
    for acct in ("cove", "meridian"):
        total = per[(acct, True)] + per[(acct, False)]
        print(f"  {acct}: {per[(acct, True)]}/{total}")
    if misses:
        print("\nMisses (look at these to improve the prompt):")
        for case, got in misses:
            print(f"  - {case['email']['subject']!r}: expected {case['expected']}, got {got}")


if __name__ == "__main__":
    main()
