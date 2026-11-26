"""SQLite storage: every email the agent saw, its drafts, and the leads table."""

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS emails (
    account TEXT NOT NULL,
    msg_id TEXT NOT NULL,
    thread_id TEXT,
    sender TEXT,
    subject TEXT,
    received_at TEXT,
    category TEXT,
    urgency TEXT,
    is_spam INTEGER,
    is_lead INTEGER,
    needs_reply INTEGER,
    reason TEXT,
    status TEXT,              -- classified | awaiting_approval | drafted | discarded | labeled
    draft TEXT,
    gmail_draft_id TEXT,
    processed_at TEXT,
    PRIMARY KEY (account, msg_id)
);
CREATE TABLE IF NOT EXISTS leads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account TEXT NOT NULL,
    email TEXT NOT NULL,
    name TEXT,
    company TEXT,
    facility_type TEXT,
    thread_id TEXT,
    first_msg_id TEXT,
    first_seen TEXT,
    last_inbound TEXT,
    status TEXT DEFAULT 'new',   -- new | talking | walkthrough | proposal | won | lost
    notes TEXT,
    UNIQUE (account, email)
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: Path | str = DB_PATH):
        self.conn = sqlite3.connect(str(path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    # ---- emails ----
    def has_email(self, account: str, msg_id: str) -> bool:
        row = self.conn.execute("SELECT 1 FROM emails WHERE account=? AND msg_id=?", (account, msg_id)).fetchone()
        return row is not None

    def save_classification(self, account: str, email: dict, c: dict) -> None:
        self.conn.execute(
            """INSERT INTO emails (account, msg_id, thread_id, sender, subject, received_at, category, urgency,
                                   is_spam, is_lead, needs_reply, reason, status, processed_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,'classified',?)
               ON CONFLICT(account, msg_id) DO UPDATE SET
                   category=excluded.category, urgency=excluded.urgency, is_spam=excluded.is_spam,
                   is_lead=excluded.is_lead, needs_reply=excluded.needs_reply, reason=excluded.reason,
                   processed_at=excluded.processed_at""",
            (account, email["id"], email.get("thread_id"), email.get("sender"), email.get("subject"),
             email.get("date"), c["category"], c["urgency"], int(c["is_spam"]), int(c["is_lead"]),
             int(c["needs_reply"]), c["reason"], now()),
        )
        self.conn.commit()

    def set_status(self, account: str, msg_id: str, status: str, **fields) -> None:
        cols = ", ".join(f"{k}=?" for k in fields)
        sql = f"UPDATE emails SET status=?{', ' + cols if cols else ''} WHERE account=? AND msg_id=?"
        self.conn.execute(sql, (status, *fields.values(), account, msg_id))
        self.conn.commit()

    def emails(self, account: Optional[str] = None, status: Optional[str] = None, limit: int = 200) -> list[dict]:
        sql, args = "SELECT * FROM emails WHERE 1=1", []
        if account:
            sql += " AND account=?"
            args.append(account)
        if status:
            sql += " AND status=?"
            args.append(status)
        sql += " ORDER BY processed_at DESC LIMIT ?"
        args.append(limit)
        return [dict(r) for r in self.conn.execute(sql, args)]

    def emails_since(self, since_iso: str) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM emails WHERE processed_at >= ? ORDER BY account, urgency DESC",
                                 (since_iso,))
        return [dict(r) for r in rows]

    # ---- leads ----
    def upsert_lead(self, account: str, email: dict, c: dict) -> None:
        sender = email.get("sender", "")
        address = sender.split("<")[-1].rstrip(">").strip().lower() if "<" in sender else sender.strip().lower()
        self.conn.execute(
            """INSERT INTO leads (account, email, name, company, facility_type, thread_id, first_msg_id,
                                  first_seen, last_inbound)
               VALUES (?,?,?,?,?,?,?,?,?)
               ON CONFLICT(account, email) DO UPDATE SET
                   last_inbound=excluded.last_inbound,
                   thread_id=excluded.thread_id,
                   name=COALESCE(leads.name, excluded.name),
                   company=COALESCE(leads.company, excluded.company),
                   facility_type=COALESCE(leads.facility_type, excluded.facility_type)""",
            (account, address, c.get("contact_name"), c.get("company"), c.get("facility_type"),
             email.get("thread_id"), email["id"], now(), email.get("date") or now()),
        )
        self.conn.commit()

    def leads(self, account: Optional[str] = None, open_only: bool = False) -> list[dict]:
        sql, args = "SELECT * FROM leads WHERE 1=1", []
        if account:
            sql += " AND account=?"
            args.append(account)
        if open_only:
            sql += " AND status NOT IN ('won','lost')"
        sql += " ORDER BY first_seen DESC"
        return [dict(r) for r in self.conn.execute(sql, args)]

    def update_lead(self, lead_id: int, **fields) -> None:
        if not fields:
            return
        cols = ", ".join(f"{k}=?" for k in fields)
        self.conn.execute(f"UPDATE leads SET {cols} WHERE id=?", (*fields.values(), lead_id))
        self.conn.commit()
