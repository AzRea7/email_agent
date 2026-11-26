"""Inbox agent dashboard.  Run:  streamlit run app.py

Approve drafts, see what came in, manage leads, check follow-ups and preview the digest.
Nothing here sends email. Approving saves a draft in Gmail for you to send yourself.
"""

from datetime import datetime

import pandas as pd
import streamlit as st

from agent import digest as digest_mod
from agent import followups as followups_mod
from agent import runtime
from agent.config import ACCOUNTS, MODEL, get_account
from agent.graph import is_waiting, resume, start

st.set_page_config(page_title="Inbox Agent", layout="wide")

# ---------- sidebar ----------
st.sidebar.title("Inbox Agent")
mode_label = st.sidebar.radio(
    "Mode",
    ["Samples (fake emails)", "Gmail: dry run", "Gmail: live"],
    help="Dry run reads Gmail but only prints what it would do. Live applies labels and saves approved drafts. "
         "Nothing is ever sent.",
)
mode = {"Samples (fake emails)": "samples", "Gmail: dry run": "dryrun", "Gmail: live": "real"}[mode_label]
chosen = st.sidebar.multiselect("Inboxes", list(ACCOUNTS), default=list(ACCOUNTS),
                                format_func=lambda k: ACCOUNTS[k].business)
max_n = st.sidebar.slider("Max emails per inbox", 5, 50, 25)
st.sidebar.caption(f"Model: `{MODEL}`")

store, graph = runtime.store(mode), runtime.app(mode)

if st.sidebar.button("Check new mail", type="primary", width="stretch"):
    if mode == "dryrun":
        runtime.reset("dryrun")
        store, graph = runtime.store(mode), runtime.app(mode)
    log = []
    with st.spinner("Reading and sorting..."):
        for key in chosen:
            try:
                mb = runtime.mailbox(key, mode)
                for email in mb.list_new(max_results=max_n):
                    if store.has_email(key, email["id"]):
                        continue
                    result = start(graph, key, email, mb, store)
                    c = result.get("classification", {})
                    log.append(f"**{ACCOUNTS[key].business}**: {email['subject']} → `{c.get('category')}`"
                               + (" · draft waiting" if is_waiting(result) else ""))
            except FileNotFoundError as exc:
                st.sidebar.error(str(exc))
            except Exception as exc:
                st.sidebar.error(f"{ACCOUNTS[key].business}: {type(exc).__name__}: {exc}")
    st.sidebar.success(f"Processed {len(log)} email(s).")
    for line in log:
        st.sidebar.markdown(f"- {line}")

# ---------- main ----------
waiting = [e for e in store.emails(status="awaiting_approval") if e["account"] in chosen]
tabs = st.tabs([f"Approve drafts ({len(waiting)})", "Inbox", "Leads", "Follow-ups", "Digest"])

with tabs[0]:
    if mode == "dryrun":
        st.info("Dry run: approving here only prints what would be saved. Switch to live to save real drafts.")
    if not waiting:
        st.write("Nothing waiting. Press **Check new mail** in the sidebar.")
    for e in waiting:
        with st.container(border=True):
            st.markdown(f"**{e['subject']}**  \nFrom: {e['sender']}  \n"
                        f"{ACCOUNTS[e['account']].business} · `{e['category']}` · urgency {e['urgency']}  \n"
                        f"_{e['reason']}_")
            body = st.text_area("Reply draft (edit freely)", e["draft"] or "", height=200,
                                key=f"draft-{e['account']}-{e['msg_id']}")
            c1, c2, _ = st.columns([1, 1, 4])
            if c1.button("Approve → Gmail draft", key=f"ok-{e['msg_id']}", type="primary"):
                resume(graph, e["account"], e["msg_id"], "approve", body, runtime.mailbox(e["account"], mode), store)
                st.toast("Saved as a Gmail draft. Open Gmail to send it.")
                st.rerun()
            if c2.button("Reject", key=f"no-{e['msg_id']}"):
                resume(graph, e["account"], e["msg_id"], "reject", None, runtime.mailbox(e["account"], mode), store)
                st.rerun()

with tabs[1]:
    rows = [e for e in store.emails(limit=500) if e["account"] in chosen]
    if rows:
        df = pd.DataFrame(rows)[["account", "processed_at", "sender", "subject", "category", "urgency",
                                 "is_lead", "status", "reason"]]
        df["account"] = df["account"].map(lambda k: ACCOUNTS[k].business)
        st.dataframe(df, width="stretch", hide_index=True)
    else:
        st.write("No emails processed yet.")

with tabs[2]:
    leads = [l for l in store.leads() if l["account"] in chosen]
    if leads:
        df = pd.DataFrame(leads)[["id", "account", "name", "company", "facility_type", "email",
                                  "first_seen", "last_inbound", "status", "notes"]]
        edited = st.data_editor(
            df, hide_index=True, width="stretch", disabled=["id", "account", "email", "first_seen",
                                                                     "last_inbound"],
            column_config={"status": st.column_config.SelectboxColumn(
                options=["new", "talking", "walkthrough", "proposal", "won", "lost"])},
            key="leads-editor")
        c1, c2, _ = st.columns([1, 1, 4])
        if c1.button("Save lead changes"):
            for row in edited.to_dict("records"):
                store.update_lead(int(row["id"]), name=row["name"], company=row["company"],
                                  facility_type=row["facility_type"], status=row["status"], notes=row["notes"])
            st.toast("Leads saved.")
        c2.download_button("Download CSV", df.to_csv(index=False).encode(), f"leads_{datetime.now():%Y-%m-%d}.csv",
                           "text/csv")
    else:
        st.write("No leads yet.")

with tabs[3]:
    if mode == "samples":
        st.info("Follow-ups read real Gmail threads, so they only work in the Gmail modes.")
    elif st.button("Check follow-ups"):
        due = followups_mod.check(store, {k: runtime.mailbox(k, mode) for k in chosen})
        if due:
            st.dataframe(pd.DataFrame(due), hide_index=True, width="stretch")
        else:
            st.write("No follow-ups due.")

with tabs[4]:
    due = [] if mode == "samples" else followups_mod.check(store, {k: runtime.mailbox(k, mode) for k in chosen}) \
        if st.checkbox("Include follow-ups (reads Gmail threads)") else []
    text = digest_mod.build(store, due)
    st.code(text, language=None)
    if mode != "samples" and st.button("Save digest as a draft to myself"):
        for key in chosen:
            acct = get_account(key)
            if acct.email:
                digest_mod.save_to_self(runtime.mailbox(key, mode), acct, text)
        st.toast("Digest saved to your drafts." if mode == "real" else "Dry run: printed only.")
