"""Graph tests with stand-in model functions, so they run without Ollama or an API key."""

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from agent.config import PROCESSED_LABEL, get_account
from agent.graph import build_graph, is_waiting, resume, start
from agent.mailbox import FakeMailbox
from agent.schemas import Classification
from agent.store import Store


def make(category, **kw):
    base = dict(category=category, is_spam=False, is_lead=False, needs_reply=False, urgency="normal",
                reason="test")
    base.update(kw)
    return Classification(**base)


ANSWERS = {
    "lead": make("commercial_lead", contact_name="Dana", company="Hotel", facility_type="hotel"),
    "spam": make("spam", is_spam=True),
    "inspector": make("inspector", needs_reply=True, urgency="high"),
    "client": make("client_request", needs_reply=True),
}


def fake_classify(account, email):
    return ANSWERS[email["kind"]]


def fake_draft(account, email, category):
    return f"Hi, thanks for writing about {email['subject']}.\n\nAustin"


def email(kind):
    return {"id": f"m-{kind}", "thread_id": f"t-{kind}", "kind": kind,
            "sender": "Dana <dana@hotel.test>", "subject": f"{kind} subject", "body": "body"}


@pytest.fixture
def env(tmp_path):
    app = build_graph(fake_classify, fake_draft, InMemorySaver())
    store = Store(tmp_path / "t.db")
    mb = FakeMailbox(get_account("cove"), emails=[])
    return app, store, mb


def test_spam_is_labeled_and_never_drafted(env):
    app, store, mb = env
    result = start(app, "cove", email("spam"), mb, store)
    assert not is_waiting(result)
    assert mb.drafts == []
    assert "Agent/Spam" in mb.labels["m-spam"] and PROCESSED_LABEL in mb.labels["m-spam"]
    assert store.emails()[0]["status"] == "labeled"


def test_lead_is_logged_and_waits_for_approval(env):
    app, store, mb = env
    result = start(app, "cove", email("lead"), mb, store)
    assert is_waiting(result)
    assert mb.drafts == []                       # nothing saved before approval
    assert store.leads()[0]["email"] == "dana@hotel.test"
    assert store.emails(status="awaiting_approval")


def test_approve_saves_edited_draft(env):
    app, store, mb = env
    start(app, "cove", email("lead"), mb, store)
    resume(app, "cove", "m-lead", "approve", "Edited reply", mb, store)
    assert mb.drafts[0]["body"] == "Edited reply"
    assert mb.drafts[0]["subject"].startswith("Re:")
    assert store.emails()[0]["status"] == "drafted"


def test_reject_saves_nothing(env):
    app, store, mb = env
    start(app, "cove", email("client"), mb, store)
    resume(app, "cove", "m-client", "reject", None, mb, store)
    assert mb.drafts == []
    assert store.emails()[0]["status"] == "discarded"


def test_inspector_is_urgent_and_not_drafted(env):
    app, store, mb = env
    result = start(app, "cove", email("inspector"), mb, store)
    assert not is_waiting(result)
    assert "Agent/Urgent" in mb.labels["m-inspector"]
