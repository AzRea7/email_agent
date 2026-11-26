"""Wires everything together for the CLI and the app.

Three modes, each with its own database, so practice runs never mix with real ones:
  samples - fake emails from samples/inbox_<account>.json
  dryrun  - reads your real Gmail, but only PRINTS labels and drafts. Its database is wiped each triage run.
  real    - your Gmail, applies labels and saves approved drafts (still never sends)
"""


from . import llm
from .config import ACCOUNTS, DATA_DIR, ROOT, get_account
from .graph import build_graph, default_checkpointer
from .mailbox import FakeMailbox, GmailMailbox
from .store import Store

MODES = ("samples", "dryrun", "real")


def _paths(mode: str):
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    prefix = "" if mode == "real" else f"{mode}_"
    return DATA_DIR / f"{prefix}agent.db", DATA_DIR / f"{prefix}checkpoints.db"


_stores: dict = {}
_apps: dict = {}   # mode -> (compiled graph, checkpointer)


def reset(mode: str) -> None:
    """Start a mode fresh (used for dry runs so a dry run never blocks a later real run)."""
    if mode == "real":
        raise ValueError("Refusing to wipe the real database.")
    if mode in _stores:
        _stores.pop(mode).conn.close()
    if mode in _apps:
        _apps.pop(mode)[1].conn.close()
    for path in _paths(mode):
        path.unlink(missing_ok=True)


def store(mode: str) -> Store:
    if mode not in _stores:
        _stores[mode] = Store(_paths(mode)[0])
    return _stores[mode]


def app(mode: str):
    if mode not in _apps:
        saver = default_checkpointer(_paths(mode)[1])
        _apps[mode] = (build_graph(lambda a, e: llm.classify(a, e), lambda a, e, c: llm.draft(a, e, c), saver), saver)
    return _apps[mode][0]


_mailboxes: dict = {}


def mailbox(account_key: str, mode: str):
    """Returns the same mailbox object for the same settings, so the sample inbox keeps its state."""
    key = (account_key, mode)
    if key not in _mailboxes:
        account = get_account(account_key)
        if mode == "samples":
            _mailboxes[key] = FakeMailbox(account, ROOT / "samples" / f"inbox_{account_key}.json")
        else:
            _mailboxes[key] = GmailMailbox(account, dry_run=(mode == "dryrun"))
    return _mailboxes[key]


def accounts(selected: str = "all") -> list[str]:
    return list(ACCOUNTS) if selected == "all" else [selected]
