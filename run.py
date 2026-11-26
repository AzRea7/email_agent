"""Command line for the inbox agent.

  python run.py triage                      # sample emails (safe, no Gmail)
  python run.py triage --real               # your Gmail, DRY RUN (reads, prints what it would do)
  python run.py triage --real --live        # your Gmail, applies labels; drafts still wait for approval
  python run.py review [--real] [--live]    # approve / edit / reject waiting drafts in the terminal
  python run.py followups [--real]
  python run.py digest [--real] [--live]    # --live saves the digest as a draft to yourself
  python run.py export-leads [--real]

The agent never sends email. Approved replies become Gmail drafts that you send yourself.
"""

import argparse
import csv
from datetime import datetime
from pathlib import Path

from agent import digest as digest_mod
from agent import followups as followups_mod
from agent import runtime
from agent.config import ROOT, get_account
from agent.graph import is_waiting, resume, start


def _mode(args) -> str:
    if not args.real:
        return "samples"
    return "real" if args.live else "dryrun"


def cmd_triage(args):
    mode = _mode(args)
    if mode == "dryrun":
        runtime.reset("dryrun")
        print("DRY RUN: reading Gmail, printing what would change. Add --live to apply labels.\n")
    st, app = runtime.store(mode), runtime.app(mode)
    for key in runtime.accounts(args.account):
        mb = runtime.mailbox(key, mode)
        emails = mb.list_new(max_results=args.max)
        print(f"== {get_account(key).business}: {len(emails)} new ==")
        for email in emails:
            if st.has_email(key, email["id"]):
                continue
            print(f"\n- {email['subject']}  ({email['sender']})")
            result = start(app, key, email, mb, st)
            c = result.get("classification", {})
            print(f"  -> {c.get('category')} | urgency {c.get('urgency')} | {c.get('reason')}")
            if is_waiting(result):
                print("  -> draft waiting for approval (run: python run.py review)")
    waiting = st.emails(status="awaiting_approval")
    print(f"\nDone. {len(waiting)} draft(s) waiting for approval.")


def cmd_review(args):
    mode = _mode(args)
    st, app = runtime.store(mode), runtime.app(mode)
    waiting = st.emails(status="awaiting_approval")
    if not waiting:
        print("Nothing waiting for approval.")
        return
    for e in waiting:
        print("\n" + "=" * 70)
        print(f"[{e['account']}] {e['subject']}\nFrom: {e['sender']}\nCategory: {e['category']} | {e['reason']}")
        print("-" * 70 + f"\n{e['draft']}\n" + "-" * 70)
        choice = input("[a]pprove  [e]dit  [r]eject  [s]kip > ").strip().lower()
        if choice == "s" or not choice:
            continue
        body = e["draft"]
        if choice == "e":
            print("Type the new reply. End with a line containing only a dot (.)")
            lines = []
            while (line := input()) != ".":
                lines.append(line)
            body, choice = "\n".join(lines), "a"
        action = "approve" if choice == "a" else "reject"
        mb = runtime.mailbox(e["account"], mode)
        resume(app, e["account"], e["msg_id"], action, body, mb, st)
        print("Saved as a Gmail draft (not sent)." if action == "approve" else "Rejected.")


def _followups(mode: str):
    mailboxes = {k: runtime.mailbox(k, mode) for k in runtime.accounts("all")}
    return followups_mod.check(runtime.store(mode), mailboxes)


def cmd_followups(args):
    due = _followups(_mode(args))
    if not due:
        print("No follow-ups due.")
    for f in due:
        print(f"[{f['account']}] {f.get('name') or f['email']} ({f.get('company') or '-'}): {f['due']}")


def cmd_digest(args):
    mode = _mode(args)
    text = digest_mod.build(runtime.store(mode), _followups(mode))
    print(text)
    if mode != "samples":
        for key in runtime.accounts(args.account):
            account = get_account(key)
            if not account.email:
                print(f"(skipping {key}: no address in .env)")
                continue
            digest_mod.save_to_self(runtime.mailbox(key, mode), account, text)


def cmd_export_leads(args):
    leads = runtime.store(_mode(args)).leads()
    out_dir = ROOT / "exports"
    out_dir.mkdir(exist_ok=True)
    path = out_dir / f"leads_{datetime.now():%Y-%m-%d}.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        if leads:
            writer = csv.DictWriter(f, fieldnames=list(leads[0].keys()))
            writer.writeheader()
            writer.writerows(leads)
    print(f"{len(leads)} leads written to {Path(path).relative_to(ROOT)}")


def main():
    p = argparse.ArgumentParser(description="Inbox agent (never sends email)")
    p.add_argument("command", choices=["triage", "review", "followups", "digest", "export-leads"])
    p.add_argument("--real", action="store_true", help="use your Gmail instead of sample emails")
    p.add_argument("--live", action="store_true", help="with --real: actually write labels and drafts")
    p.add_argument("--account", default="all", choices=["all", "cove", "meridian"])
    p.add_argument("--max", type=int, default=25, help="max emails per inbox per run")
    args = p.parse_args()
    {"triage": cmd_triage, "review": cmd_review, "followups": cmd_followups,
     "digest": cmd_digest, "export-leads": cmd_export_leads}[args.command](args)


if __name__ == "__main__":
    main()
