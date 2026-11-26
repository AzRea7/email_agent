"""The daily digest: what came in, what needs you, what's overdue."""

from datetime import datetime, timedelta, timezone

from .config import ACCOUNTS


def build(store, followups: list[dict], hours: int = 24) -> str:
    since = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat(timespec="seconds")
    emails = store.emails_since(since)
    waiting = store.emails(status="awaiting_approval")
    lines = [f"Daily inbox digest, {datetime.now().strftime('%a %b %d, %Y')}", ""]

    urgent = [e for e in emails if e["urgency"] == "high"]
    if urgent:
        lines.append("URGENT")
        lines += [f"  - [{e['account']}] {e['subject']} (from {e['sender']}): {e['reason']}" for e in urgent]
        lines.append("")

    lines.append(f"Drafts waiting for your approval: {len(waiting)}")
    lines += [f"  - [{e['account']}] {e['subject']}" for e in waiting[:10]]
    lines.append("")

    leads = [e for e in emails if e["is_lead"]]
    lines.append(f"New leads in the last {hours} h: {len(leads)}")
    lines += [f"  - [{e['account']}] {e['sender']}: {e['subject']}" for e in leads]
    lines.append("")

    lines.append(f"Follow-ups due: {len(followups)}")
    lines += [f"  - [{f['account']}] {f.get('name') or f['email']}: {f['due']}" for f in followups]
    lines.append("")

    for key in ACCOUNTS:
        mine = [e for e in emails if e["account"] == key]
        if not mine:
            continue
        counts: dict[str, int] = {}
        for e in mine:
            counts[e["category"]] = counts.get(e["category"], 0) + 1
        summary = ", ".join(f"{k} {v}" for k, v in sorted(counts.items(), key=lambda kv: -kv[1]))
        lines.append(f"{ACCOUNTS[key].business}: {len(mine)} emails ({summary})")

    lines += ["", "Nothing was sent. Drafts are in Gmail for you to review and send."]
    return "\n".join(lines)


def save_to_self(mailbox, account, text: str) -> str:
    """Saves the digest as a draft addressed to yourself (the agent never sends)."""
    subject = f"Inbox digest {datetime.now().strftime('%b %d')}"
    return mailbox.create_draft(to=account.email, subject=subject, body=text)
