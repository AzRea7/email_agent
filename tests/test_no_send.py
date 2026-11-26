"""The agent must never be able to send email. This test fails if any send call appears in the code."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FORBIDDEN = [
    r"\.send\(",                 # messages().send(...) / drafts().send(...)
    r"gmail\.send",              # the send-only OAuth scope
    r"smtplib",                  # sending through SMTP instead
    r"def send",                 # a send helper
]


def test_no_send_anywhere():
    offenders = []
    for path in list(ROOT.glob("agent/*.py")) + list(ROOT.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        for pattern in FORBIDDEN:
            if re.search(pattern, text):
                offenders.append(f"{path.relative_to(ROOT)}: {pattern}")
    assert not offenders, "Send capability found:\n" + "\n".join(offenders)
