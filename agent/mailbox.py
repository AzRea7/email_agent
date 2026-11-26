"""Mailboxes the graph can use.

GmailMailbox  - your real Google Workspace inbox. Reads mail, adds labels, saves drafts.
                It has NO send method, on purpose. tests/test_no_send.py enforces that.
                With dry_run=True (the default) it reads for real but only prints what it would write.
FakeMailbox   - sample emails from a JSON file, for learning, demos and tests.
"""

import base64
import json
import re
from datetime import datetime, timezone
from email.mime.text import MIMEText
from email.utils import parseaddr
from html import unescape
from pathlib import Path
from typing import Optional

from .config import PROCESSED_LABEL, Account

# gmail.modify = read, label and create drafts. (Google has no narrower scope that allows drafts.)
SCOPES = ["https://www.googleapis.com/auth/gmail.modify"]


def _label_query(name: str) -> str:
    """Gmail search syntax for a nested label: 'Agent/Processed' -> 'agent-processed'."""
    return re.sub(r"[\s/]+", "-", name.lower())


def _html_to_text(html: str) -> str:
    html = re.sub(r"(?is)<(script|style).*?</\1>", " ", html)
    text = re.sub(r"(?s)<br\s*/?>|</p>", "\n", html)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    return re.sub(r"[ \t]+", " ", unescape(text)).strip()


def _decode(data: str) -> str:
    return base64.urlsafe_b64decode(data.encode()).decode("utf-8", errors="replace")


def _extract_body(payload: dict) -> str:
    """Prefer text/plain; fall back to text/html with the tags stripped."""
    plain, html = [], []

    def walk(part: dict):
        mime = part.get("mimeType", "")
        data = part.get("body", {}).get("data")
        if data and mime == "text/plain":
            plain.append(_decode(data))
        elif data and mime == "text/html":
            html.append(_decode(data))
        for sub in part.get("parts", []) or []:
            walk(sub)

    walk(payload)
    if plain:
        return "\n".join(plain).strip()
    if html:
        return _html_to_text("\n".join(html))
    return ""


def _reply_subject(subject: str) -> str:
    return subject if subject.lower().startswith("re:") else f"Re: {subject}"


class GmailMailbox:
    def __init__(self, account: Account, dry_run: bool = True):
        self.account = account
        self.dry_run = dry_run
        self._service = None
        self._labels: dict[str, str] = {}

    # ---- connection ----
    @property
    def service(self):
        if self._service is None:
            from google.auth.transport.requests import Request
            from google.oauth2.credentials import Credentials
            from google_auth_oauthlib.flow import InstalledAppFlow
            from googleapiclient.discovery import build

            creds = None
            if self.account.token_file.exists():
                creds = Credentials.from_authorized_user_file(str(self.account.token_file), SCOPES)
            if not creds or not creds.valid:
                if creds and creds.expired and creds.refresh_token:
                    creds.refresh(Request())
                else:
                    if not self.account.credentials_file.exists():
                        raise FileNotFoundError(
                            f"Missing {self.account.credentials_file}. See docs/setup.md, 'Connect Gmail'.")
                    flow = InstalledAppFlow.from_client_secrets_file(str(self.account.credentials_file), SCOPES)
                    creds = flow.run_local_server(port=0, login_hint=self.account.email or None)
                self.account.token_file.parent.mkdir(exist_ok=True)
                self.account.token_file.write_text(creds.to_json())
            self._service = build("gmail", "v1", credentials=creds, cache_discovery=False)
        return self._service

    # ---- reading ----
    def list_new(self, max_results: int = 25, newer_than_days: int = 2) -> list[dict]:
        q = f"in:inbox newer_than:{newer_than_days}d -label:{_label_query(PROCESSED_LABEL)}"
        resp = self.service.users().messages().list(userId="me", q=q, maxResults=max_results).execute()
        return [self.get_email(m["id"]) for m in resp.get("messages", [])]

    def get_email(self, msg_id: str) -> dict:
        msg = self.service.users().messages().get(userId="me", id=msg_id, format="full").execute()
        headers = {h["name"].lower(): h["value"] for h in msg["payload"].get("headers", [])}
        return {
            "id": msg["id"],
            "thread_id": msg.get("threadId"),
            "sender": headers.get("from", ""),
            "to": headers.get("to", ""),
            "subject": headers.get("subject", "(no subject)"),
            "date": datetime.fromtimestamp(int(msg["internalDate"]) / 1000, timezone.utc).isoformat(),
            "message_id_header": headers.get("message-id"),
            "body": _extract_body(msg["payload"]),
        }

    def thread_messages(self, thread_id: str) -> list[dict]:
        """Who sent each message in a thread, and when. Used for follow-up reminders."""
        t = self.service.users().threads().get(userId="me", id=thread_id, format="metadata",
                                               metadataHeaders=["From"]).execute()
        me = self.account.email.lower()
        out = []
        for m in t.get("messages", []):
            frm = next((h["value"] for h in m["payload"].get("headers", []) if h["name"].lower() == "from"), "")
            out.append({
                "from_me": parseaddr(frm)[1].lower() == me,
                "date": datetime.fromtimestamp(int(m["internalDate"]) / 1000, timezone.utc),
                "is_draft": "DRAFT" in m.get("labelIds", []),
            })
        return [m for m in out if not m["is_draft"]]

    # ---- writing (labels and drafts only) ----
    def _label_id(self, name: str) -> str:
        if not self._labels:
            for lab in self.service.users().labels().list(userId="me").execute().get("labels", []):
                self._labels[lab["name"]] = lab["id"]
        if name not in self._labels:
            created = self.service.users().labels().create(
                userId="me", body={"name": name, "labelListVisibility": "labelShow",
                                   "messageListVisibility": "show"}).execute()
            self._labels[name] = created["id"]
        return self._labels[name]

    def add_labels(self, msg_id: str, names: list[str]) -> None:
        if self.dry_run:
            print(f"  [dry run] would label {msg_id}: {', '.join(names)}")
            return
        ids = [self._label_id(n) for n in names]
        self.service.users().messages().modify(userId="me", id=msg_id, body={"addLabelIds": ids}).execute()

    def create_draft(self, to: str, subject: str, body: str,
                     thread_id: Optional[str] = None, in_reply_to: Optional[str] = None) -> str:
        """Saves a draft in Gmail. You open Gmail and send it yourself."""
        if self.dry_run:
            print(f"  [dry run] would save draft to {to}: {_reply_subject(subject)}")
            return "dry-run"
        mime = MIMEText(body)
        mime["To"] = to
        mime["Subject"] = _reply_subject(subject) if in_reply_to else subject
        if in_reply_to:
            mime["In-Reply-To"] = in_reply_to
            mime["References"] = in_reply_to
        message = {"raw": base64.urlsafe_b64encode(mime.as_bytes()).decode()}
        if thread_id:
            message["threadId"] = thread_id
        draft = self.service.users().drafts().create(userId="me", body={"message": message}).execute()
        return draft["id"]


class FakeMailbox:
    """Sample emails from a JSON file. Writes are recorded in memory and printed."""

    def __init__(self, account: Account, path: Optional[Path] = None, emails: Optional[list[dict]] = None):
        self.account = account
        if emails is None:
            data = json.loads(Path(path).read_text(encoding="utf-8")) if path else []
            emails = [item.get("email", item) | {"id": item["id"]} for item in data]
        self.emails = emails
        self.labels: dict[str, list[str]] = {}
        self.drafts: list[dict] = []
        self.dry_run = False

    def list_new(self, max_results: int = 25, newer_than_days: int = 2) -> list[dict]:
        return [e for e in self.emails if PROCESSED_LABEL not in self.labels.get(e["id"], [])][:max_results]

    def thread_messages(self, thread_id: str) -> list[dict]:
        return []

    def add_labels(self, msg_id: str, names: list[str]) -> None:
        self.labels.setdefault(msg_id, []).extend(names)
        print(f"  [sample] labeled {msg_id}: {', '.join(names)}")

    def create_draft(self, to: str, subject: str, body: str,
                     thread_id: Optional[str] = None, in_reply_to: Optional[str] = None) -> str:
        self.drafts.append({"to": to, "subject": _reply_subject(subject), "body": body})
        print(f"  [sample] saved draft to {to}: {_reply_subject(subject)}")
        return f"sample-draft-{len(self.drafts)}"
