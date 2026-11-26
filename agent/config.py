"""Settings, read from .env. Nothing private is hard-coded here."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

SECRETS_DIR = ROOT / "secrets"
DATA_DIR = ROOT / "data"
DATA_DIR.mkdir(exist_ok=True)

DB_PATH = DATA_DIR / "agent.db"                # emails, leads, drafts
CHECKPOINT_PATH = DATA_DIR / "checkpoints.db"  # LangGraph run state (for approvals)

MODEL = os.getenv("MODEL", "ollama:llama3.2")
SIGNER_NAME = os.getenv("SIGNER_NAME", "Austin")

# Until this is "true", Cove drafts never claim certification or quote prices.
CPO_PASSED = os.getenv("CPO_PASSED", "false").lower() == "true"

# Labels the agent applies in Gmail. All live under one parent so they're easy to find.
LABEL_PREFIX = "Agent"
PROCESSED_LABEL = f"{LABEL_PREFIX}/Processed"


@dataclass(frozen=True)
class Account:
    key: str            # "cove" or "meridian"
    business: str       # display name used in drafts
    email: str          # the inbox address (from .env)

    @property
    def credentials_file(self) -> Path:
        return SECRETS_DIR / f"credentials_{self.key}.json"

    @property
    def token_file(self) -> Path:
        return SECRETS_DIR / f"token_{self.key}.json"


ACCOUNTS: dict[str, Account] = {
    "cove": Account("cove", os.getenv("COVE_NAME", "Cove Pool Solutions"), os.getenv("COVE_EMAIL", "")),
    "meridian": Account("meridian", os.getenv("MERIDIAN_NAME", "Meridian"), os.getenv("MERIDIAN_EMAIL", "")),
}


def get_account(key: str) -> Account:
    if key not in ACCOUNTS:
        raise ValueError(f"Unknown account '{key}'. Use one of: {', '.join(ACCOUNTS)}")
    return ACCOUNTS[key]
