"""Follow-up reminders for open leads.

Cadence from the Cove revenue plan: if you replied and they went quiet, nudge on day 3, 7, 10 and 21.
If they wrote last and you haven't answered for a day, that's flagged too.
"""

from datetime import datetime, timezone

CADENCE_DAYS = [3, 7, 10, 21]


def check(store, mailboxes: dict, today: datetime | None = None) -> list[dict]:
    today = today or datetime.now(timezone.utc)
    out = []
    for lead in store.leads(open_only=True):
        mailbox = mailboxes.get(lead["account"])
        if mailbox is None or not lead.get("thread_id"):
            continue
        try:
            msgs = mailbox.thread_messages(lead["thread_id"])
        except Exception as exc:
            out.append({**_who(lead), "due": f"couldn't read thread ({exc})", "days": None})
            continue
        if not msgs:
            continue
        last = msgs[-1]
        days = (today - last["date"]).days
        if not last["from_me"]:
            if days >= 1:
                out.append({**_who(lead), "due": f"They're waiting on your reply ({days} days)", "days": days})
            continue
        passed = [d for d in CADENCE_DAYS if days >= d]
        if passed:
            n = len(passed)
            note = "last try, then mark lost" if n == len(CADENCE_DAYS) else f"follow-up #{n}"
            out.append({**_who(lead), "due": f"No answer for {days} days: {note}", "days": days})
    return sorted(out, key=lambda r: -(r["days"] or 0))


def _who(lead: dict) -> dict:
    return {"account": lead["account"], "lead_id": lead["id"], "email": lead["email"],
            "name": lead.get("name"), "company": lead.get("company")}
