"""The model calls. Kept separate so tests can swap in fakes without a model running."""

import os
from functools import lru_cache

from langchain.chat_models import init_chat_model
from langchain_core.messages import HumanMessage

from .config import MODEL, Account
from .prompts import CATEGORIES, classify_prompt, draft_prompt
from .schemas import FALLBACK, Classification


@lru_cache(maxsize=1)
def _model():
    return init_chat_model(MODEL, temperature=0)


def callbacks() -> list:
    """Langfuse tracing, only if its keys are in .env."""
    if not (os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY")):
        return []
    try:
        from langfuse.langchain import CallbackHandler
        return [CallbackHandler()]
    except Exception as exc:  # tracing must never break the agent
        print(f"(Langfuse tracing off: {exc})")
        return []


def classify(account: Account, email: dict) -> Classification:
    try:
        structured = _model().with_structured_output(Classification)
        result = structured.invoke([HumanMessage(content=classify_prompt(account, email))],
                                   config={"callbacks": callbacks()})
        if result is None:
            return FALLBACK
        if result.category not in CATEGORIES[account.key]:
            result.category = "other"
        return result
    except Exception as exc:
        print(f"  ! classify failed ({type(exc).__name__}: {exc}); marking as 'other' for review")
        return FALLBACK


def draft(account: Account, email: dict, category: str) -> str:
    response = _model().invoke([HumanMessage(content=draft_prompt(account, email, category))],
                               config={"callbacks": callbacks()})
    return str(response.content).strip()
