# Phase 1: the course graph

**Goal:** `email_agent.py` runs both sample emails. The legit one gets a drafted reply, and the spam one gets filed as spam.

Read along with the course page: huggingface.co/learn/agents-course/unit2/langgraph/first_graph. Type the code yourself rather than pasting it. Typing it is how it sticks.

## The 4 ideas you're learning

| Idea | Plain meaning |
|---|---|
| **State** | One dictionary that every step reads from and writes to. It's the agent's memory for one email |
| **Node** | One step, as a Python function: it takes the state and returns only the fields it changed |
| **Edge** | "After this step, go to that step" |
| **Conditional edge** | A fork: a small function looks at the state and picks the next step (spam or legitimate) |

## Step 0: set up (10 min)

In PowerShell, inside `Desktop\email_agent`:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

If `Activate.ps1` is blocked, run `Set-ExecutionPolicy -Scope Process Bypass` first. That only lasts for the current window.

Open `.env`, set `MODEL`, and paste in the API key for that provider. The course uses OpenAI. Claude works too: set `MODEL=anthropic:claude-haiku-5-5` and fill in `ANTHROPIC_API_KEY`.

## Step 1: imports, model, state

Create `email_agent.py`:

```python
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
    email: Dict[str, Any]            # sender, subject, body
    is_spam: Optional[bool]
    spam_reason: Optional[str]
    email_category: Optional[str]
    email_draft: Optional[str]
    messages: List[Dict[str, Any]]   # what we sent the model and what it said
```

`init_chat_model` reads strings like `openai:gpt-4o-mini`, so switching providers means editing `.env` only, not the code. That's a small change from the course, which hard-codes `ChatOpenAI`.

## Step 2: the nodes

```python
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

    is_spam = "spam" in text and "not spam" not in text
    spam_reason = text.split("reason:")[1].strip() if is_spam and "reason:" in text else None

    category = None
    if not is_spam:
        for c in ["inquiry", "complaint", "thank you", "request", "information"]:
            if c in text:
                category = c
                break

    messages = state.get("messages", []) + [
        {"role": "user", "content": prompt},
        {"role": "assistant", "content": response.content},
    ]
    return {"is_spam": is_spam, "spam_reason": spam_reason,
            "email_category": category, "messages": messages}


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
```

Notice that every node returns **only what it changed**. LangGraph merges that into the state for you.

## Step 3: the fork and the graph

```python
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
graph.add_conditional_edges("classify_email", route_email,
                            {"spam": "handle_spam", "legitimate": "draft_response"})
graph.add_edge("handle_spam", END)
graph.add_edge("draft_response", "notify")
graph.add_edge("notify", END)

app = graph.compile()
```

## Step 4: run it on the samples

```python
if __name__ == "__main__":
    with open("samples/emails.json", encoding="utf-8") as f:
        samples = json.load(f)

    for s in samples:
        print(f"\n--- {s['id']} (expected: {s['expected']}) ---")
        result = app.invoke({
            "email": s["email"], "is_spam": None, "spam_reason": None,
            "email_category": None, "email_draft": None, "messages": [],
        })
        got = "spam" if result["is_spam"] else "legitimate"
        print(f"Result: {got} {'OK' if got == s['expected'] else 'WRONG'}")
```

Run it:

```powershell
python email_agent.py
```

**Done when:** `legit-1` prints a draft and `OK`, and `spam-1` prints a spam reason and `OK`.

## Step 5: commit and push

One time only: create an empty repo named `email_agent` at github.com/new under **AzRea7**. Don't add a README, .gitignore or license there, since this folder already has them. Then:

```powershell
git add .
git commit -m "Phase 1: course email-sorting graph"
git remote add origin https://github.com/AzRea7/email_agent.git
git push -u origin main
```

Before `git commit`, run `git status` and make sure `.env` is **not** in the list. If a sign-in window opens, sign in as AzRea7, not MeridianSysAdmin. After that, add one line to `docs/log.md`.

## Questions to answer in the log (this is the learning part)

1. Why does each node return a partial dictionary instead of the whole state?
2. The spam check is `"spam" in text and "not spam" not in text`. Write an email that fools it. *(Phase 3 fixes this with structured output.)*
3. What would happen if `route_email` returned a string that isn't in the mapping?

## If something breaks

| Error | Likely cause |
|---|---|
| `KeyError: 'MODEL'` | `.env` is missing, or you're running from a different folder |
| `AuthenticationError` / 401 | The API key is wrong, or it's for the other provider |
| `ModuleNotFoundError` | The venv isn't active. Run `.\.venv\Scripts\Activate.ps1` again |
| Both emails come out spam | Print `response.content` and look at the wording. The parsing is naive on purpose |
