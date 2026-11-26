"""The LangGraph workflow.

START -> classify --spam / no reply--> label -> END
                 --lead--> log_lead -> draft -> approval --approve--> save_draft -> label -> END
                 --needs reply--> draft -> approval --reject--> label -> END

`approval` pauses the run (LangGraph interrupt) until you approve, edit or reject the draft.
The run's state is saved by the checkpointer, so you can approve hours later from the app.

The mailbox (Gmail or a fake) and the store are passed in through config["configurable"],
so the graph itself has no idea whether it's touching a real inbox.
"""

import sqlite3
from typing import Any, Callable, Optional, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from .config import CHECKPOINT_PATH, LABEL_PREFIX, PROCESSED_LABEL, get_account
from .prompts import DRAFT_CATEGORIES, HIGH_URGENCY_CATEGORIES, LEAD_CATEGORIES
from .schemas import Classification


class InboxState(TypedDict, total=False):
    account: str                     # "cove" or "meridian"
    email: dict[str, Any]            # id, thread_id, sender, subject, body, date, message_id_header
    classification: dict[str, Any]
    draft: Optional[str]
    decision: Optional[str]          # approve | reject
    actions: list[str]               # what the agent did, for the log


Classifier = Callable[..., Classification]
Drafter = Callable[..., str]


def _deps(config: RunnableConfig):
    c = config["configurable"]
    return c["mailbox"], c["store"]


def build_graph(classifier: Classifier, drafter: Drafter, checkpointer=None):
    def classify(state: InboxState, config: RunnableConfig):
        account = get_account(state["account"])
        c = classifier(account, state["email"])
        if c.category == "spam":
            c.is_spam, c.needs_reply, c.is_lead = True, False, False
        if c.category in LEAD_CATEGORIES[account.key]:
            c.is_lead, c.needs_reply = True, True
        else:
            c.is_lead = False
        if c.category in HIGH_URGENCY_CATEGORIES:
            c.urgency = "high"
        # Drafts only for the categories worth answering; the model's needs_reply can't override that.
        c.needs_reply = c.category in DRAFT_CATEGORIES[account.key]
        _, store = _deps(config)
        store.save_classification(account.key, state["email"], c.model_dump())
        return {"classification": c.model_dump(), "actions": [f"classified as {c.category} ({c.urgency})"]}

    def route_after_classify(state: InboxState) -> str:
        c = state["classification"]
        if c["is_spam"]:
            return "label"
        if c["is_lead"]:
            return "log_lead"
        if c["needs_reply"]:
            return "draft"
        return "label"

    def log_lead(state: InboxState, config: RunnableConfig):
        _, store = _deps(config)
        store.upsert_lead(state["account"], state["email"], state["classification"])
        return {"actions": state.get("actions", []) + ["logged lead"]}

    def draft(state: InboxState, config: RunnableConfig):
        account = get_account(state["account"])
        text = drafter(account, state["email"], state["classification"]["category"])
        _, store = _deps(config)
        store.set_status(account.key, state["email"]["id"], "awaiting_approval", draft=text)
        return {"draft": text, "actions": state.get("actions", []) + ["drafted reply"]}

    def approval(state: InboxState):
        # Pauses here. The app (or CLI) resumes with {"action": "approve"|"reject", "body": "..."}.
        answer = interrupt({
            "account": state["account"],
            "msg_id": state["email"]["id"],
            "subject": state["email"].get("subject"),
            "sender": state["email"].get("sender"),
            "draft": state["draft"],
        })
        action = answer.get("action", "reject")
        body = answer.get("body") or state["draft"]
        return {"decision": action, "draft": body}

    def route_after_approval(state: InboxState) -> str:
        return "save_draft" if state.get("decision") == "approve" else "label"

    def save_draft(state: InboxState, config: RunnableConfig):
        mailbox, store = _deps(config)
        email = state["email"]
        draft_id = mailbox.create_draft(
            to=email["sender"],
            subject=email.get("subject", ""),
            body=state["draft"],
            thread_id=email.get("thread_id"),
            in_reply_to=email.get("message_id_header"),
        )
        store.set_status(state["account"], email["id"], "drafted", draft=state["draft"], gmail_draft_id=draft_id)
        return {"actions": state.get("actions", []) + ["saved Gmail draft (not sent)"]}

    def label(state: InboxState, config: RunnableConfig):
        mailbox, store = _deps(config)
        c = state["classification"]
        labels = [f"{LABEL_PREFIX}/{c['category'].replace('_', ' ').title()}", PROCESSED_LABEL]
        if c["urgency"] == "high":
            labels.append(f"{LABEL_PREFIX}/Urgent")
        mailbox.add_labels(state["email"]["id"], labels)
        msg_id = state["email"]["id"]
        if state.get("decision") == "reject":
            store.set_status(state["account"], msg_id, "discarded")
        elif state.get("decision") != "approve":
            store.set_status(state["account"], msg_id, "labeled")
        return {"actions": state.get("actions", []) + [f"labeled {', '.join(labels)}"]}

    g = StateGraph(InboxState)
    g.add_node("classify", classify)
    g.add_node("log_lead", log_lead)
    g.add_node("draft", draft)
    g.add_node("approval", approval)
    g.add_node("save_draft", save_draft)
    g.add_node("label", label)

    g.add_edge(START, "classify")
    g.add_conditional_edges("classify", route_after_classify,
                            {"label": "label", "log_lead": "log_lead", "draft": "draft"})
    g.add_edge("log_lead", "draft")
    g.add_edge("draft", "approval")
    g.add_conditional_edges("approval", route_after_approval, {"save_draft": "save_draft", "label": "label"})
    g.add_edge("save_draft", "label")
    g.add_edge("label", END)
    return g.compile(checkpointer=checkpointer)


def default_checkpointer(path=CHECKPOINT_PATH) -> SqliteSaver:
    return SqliteSaver(sqlite3.connect(str(path), check_same_thread=False))


def thread_config(account: str, msg_id: str, mailbox, store) -> dict:
    """One LangGraph thread per email, so each approval can be resumed on its own."""
    return {"configurable": {"thread_id": f"{account}:{msg_id}", "mailbox": mailbox, "store": store}}


def start(app, account: str, email: dict, mailbox, store) -> dict:
    cfg = thread_config(account, email["id"], mailbox, store)
    return app.invoke({"account": account, "email": email, "actions": []}, cfg)


def resume(app, account: str, msg_id: str, action: str, body: Optional[str], mailbox, store) -> dict:
    cfg = thread_config(account, msg_id, mailbox, store)
    return app.invoke(Command(resume={"action": action, "body": body}), cfg)


def is_waiting(result: dict) -> bool:
    return bool(result.get("__interrupt__"))
