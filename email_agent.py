"""Phase 1: the Hugging Face Agents Course email graph (Unit 2.3), kept as the learning version.

The real agent lives in agent/ (run.py and app.py). This file stays simple on purpose:
read -> classify -> spam? -> handle_spam | draft_response -> notify
"""

import json
import os
from typing import Any, Dict, List, Optional, TypedDict

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain_core.messages import HumanMessage
from langgraph.graph import END, START, StateGraph

load_dotenv()
model = init_chat_model(os.environ["MODEL"], temperature=0)


class EmailState(TypedDict):
    email: Dict[str, Any]
    is_spam: Optional[bool]
    spam_reason: Optional[str]
    email_category: Optional[str]
    email_draft: Optional[str]
    messages: List[Dict[str, Any]]


def read_email(state: EmailState):
    email = state["email"]
    print(f"Processing email from {email['sender']}: {email['subject']}")
    return {}


def classify_email(state: EmailState):
    email = state["email"]
    prompt = f"""You are an assistant sorting an inbox. Decide if this email is spam or legitimate.
If it is spam, say "spam" and give a short reason after "reason:".
If it is legitimate, say "legitimate" and give one category: inquiry, complaint, thank you, request, information.

From: {email['sender']}
Subject: {email['subject']}
Body: {email['body']}"""
    response = model.invoke([HumanMessage(content=prompt)])
    text = response.content.lower()
    is_spam = "spam" in text and "not spam" not in text and "legitimate" not in text
    spam_reason = text.split("reason:")[1].strip() if is_spam and "reason:" in text else None
    category = None
    if not is_spam:
        category = next((c for c in ["inquiry", "complaint", "thank you", "request", "information"] if c in text), None)
    messages = state.get("messages", []) + [
        {"role": "user", "content": prompt},
        {"role": "assistant", "content": response.content},
    ]
    return {"is_spam": is_spam, "spam_reason": spam_reason, "email_category": category, "messages": messages}


def handle_spam(state: EmailState):
    print(f"Marked as spam. Reason: {state['spam_reason']}")
    return {}


def draft_response(state: EmailState):
    email = state["email"]
    category = state["email_category"] or "general"
    prompt = f"""Draft a short, polite preliminary reply to this {category} email.
It will be reviewed and edited by a person before anything is sent.

From: {email['sender']}
Subject: {email['subject']}
Body: {email['body']}"""
    response = model.invoke([HumanMessage(content=prompt)])
    messages = state.get("messages", []) + [
        {"role": "user", "content": prompt},
        {"role": "assistant", "content": response.content},
    ]
    return {"email_draft": response.content, "messages": messages}


def notify(state: EmailState):
    email = state["email"]
    print("=" * 50)
    print(f"Email from {email['sender']} | {email['subject']}")
    print(f"Category: {state['email_category']}")
    print("Draft for your review:\n")
    print(state["email_draft"])
    print("=" * 50)
    return {}


def route_email(state: EmailState) -> str:
    return "spam" if state["is_spam"] else "legitimate"


graph = StateGraph(EmailState)
graph.add_node("read_email", read_email)
graph.add_node("classify_email", classify_email)
graph.add_node("handle_spam", handle_spam)
graph.add_node("draft_response", draft_response)
graph.add_node("notify", notify)
graph.add_edge(START, "read_email")
graph.add_edge("read_email", "classify_email")
graph.add_conditional_edges("classify_email", route_email, {"spam": "handle_spam", "legitimate": "draft_response"})
graph.add_edge("handle_spam", END)
graph.add_edge("draft_response", "notify")
graph.add_edge("notify", END)
app = graph.compile()

if __name__ == "__main__":
    with open("samples/emails.json", encoding="utf-8") as f:
        samples = json.load(f)
    for s in samples:
        print(f"\n--- {s['id']} (expected: {s['expected']}) ---")
        result = app.invoke({"email": s["email"], "is_spam": None, "spam_reason": None,
                             "email_category": None, "email_draft": None, "messages": []})
        got = "spam" if result["is_spam"] else "legitimate"
        print(f"Result: {got} {'OK' if got == s['expected'] else 'WRONG'}")
