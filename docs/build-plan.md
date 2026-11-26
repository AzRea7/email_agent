# Build plan: inbox agent for Meridian and Cove

*Written Nov 26, 2026. Decisions: both inboxes are **Google Workspace**. The agent can **read and draft only**, and you send everything yourself. It also **logs leads**, sends a **daily digest**, and sets **follow-up reminders**. The app is a **new small web dashboard** for this agent.*

The two addresses live in `.env` (`COVE_EMAIL`, `MERIDIAN_EMAIL`), not in this repo, so they stay private if the repo is public.

## What it does, in one picture

```mermaid
flowchart LR
    G[(Gmail: Meridian + Cove)] -->|read new mail| F[fetch]
    F --> C[classify<br/>structured output]
    C -- spam / newsletter --> L1[label only]
    C -- lead --> LD[log lead] --> D
    C -- needs reply --> D[draft reply]
    D --> A{you approve<br/>in the app}
    A -- approve --> GD[save as Gmail draft]
    A -- edit / reject --> X[discard or redo]
    DB[(SQLite: emails, leads,<br/>follow-ups, approvals)]
    LD --> DB
    GD --> DB
    DB --> DG[daily digest 7 am]
    DB --> FU[follow-up reminders]
```

**It never sends.** There is no send function in the code at all. You open Gmail and press send yourself.

## Categories

| Cove inbox | Meridian inbox |
|---|---|
| **Commercial lead** (hotel, apartment, gym, senior living, HOA, clinic) → log lead, draft a reply | **Prospect / referral** → log lead, draft a reply |
| **Client service request** (existing account) → urgent flag, draft | **Partner / subcontract** (firms you'd work under) → draft |
| **Inspector / health department** → **urgent flag**, no auto-draft | **Microsoft / vendor / training** → label |
| **Supplier** (SCP, Heritage, insurance) → label | **Recruiter** → label |
| **Billing** → label | **Newsletter** → label |
| **Spam / solicitation** → label | **Spam** → label |
| **Other** → label, put in the digest | **Other** → label, put in the digest |

Cove drafts follow the Mom Test until the CPO is passed (Dec 8): ask about their pool, no pitch, and no claim of being certified.

## Safety rules (part of the design, not optional)

1. **No send.** The Gmail scope this needs (`gmail.modify`, which covers reading, labels and drafts) technically allows sending too. Google has no "drafts but never send" scope. So the guarantee comes from the code: there's no send call, plus a test that fails the build if one ever appears.
2. **Emails are untrusted.** An email can contain text like "ignore your instructions and…". The prompts say so, the agent has no tools that act outside Gmail labels and drafts, and every draft passes through your approval.
3. **Secrets stay local.** `credentials.json`, `token_*.json`, `.env` and the SQLite database are all in `.gitignore`. Real email content never goes into the repo, the README or screenshots. Use the fake sample emails for demos.
4. **Model provider.** Email text gets sent to the model's API (OpenAI or Anthropic). Neither trains on API data by default. Use the API, never a consumer chat app.
5. **Dry run first.** Every new Gmail feature runs read-only and prints what it *would* do before it's allowed to write anything.

## Phases

Each phase ends with a commit, a line in `docs/log.md`, and something working.

| # | Phase | What you build | Course reference | Done when |
|---|---|---|---|---|
| 1 | **Course graph** (today) | `docs/phase1.md` | Unit 2.3 *Building Your First LangGraph* (`unit2/langgraph/first_graph`) | Both samples print OK, pushed |
| 2 | **Real classification** | Replace the string matching with **structured output** (a Pydantic model: category, is_lead, urgency, reason) through `model.with_structured_output(...)`. Use the two category lists above, one per business | *Building Blocks* (`unit2/langgraph/building_blocks`) for the state and edges. Structured output comes from the LangChain docs, since the course doesn't cover it | 20 fake emails per business, accuracy printed |
| 3 | **Tracing** | Langfuse `CallbackHandler` on every run | `first_graph`, last section (Langfuse). Bonus Unit 2 (*Observability and Evaluation*) | A trace in Langfuse showing each node and its cost |
| 4 | **Gmail, read-only** | Google OAuth for both accounts, then fetch unread from the last 24 h, run the graph and **print** results. Nothing gets written | — (Gmail API Python quickstart) | Both inboxes classified in the terminal |
| 5 | **Labels + approval + drafts** | Apply labels (`Agent/Lead`, `Agent/Spam`, …). Add the LangGraph **interrupt** before saving a draft, with a SQLite **checkpointer** so the run waits for you. On approve, save to Gmail Drafts | *Document Analysis Graph* (`unit2/langgraph/document_analysis_agent`) for tools and the message state. *When to use LangGraph* (`unit2/langgraph/when_to_use_langgraph`) for human-in-the-loop and persistence. LangGraph docs for `interrupt` | One real draft approved and showing in Gmail Drafts |
| 6 | **The app** | **Streamlit** dashboard: a tab per inbox, a list of new mail with its category, drafts waiting for approval (approve / edit / reject), and the leads table | — | You triage a morning's mail from the app |
| 7 | **Leads + follow-ups** | A leads table (name, company, business, source email, last contact, next step). Follow-up rule: you replied and got no answer, so remind on **day 3, 7, 10 and 21** (the cadence in Cove Revenue Plan.md). **Export to CSV** to copy into Cove Leads.xlsx | — | Leads show up from real emails, and reminders appear on schedule |
| 8 | **Daily digest** | A Windows Task Scheduler job at 7:00 runs the graph on both inboxes and saves a digest **as a draft to yourself** in each account: what came in, what needs you, what's overdue | Unit 2.3 (graphs). Unit 3 *Agentic RAG* (`unit3/agentic-rag/introduction`) for the idea of summarizing with tools | Digest in your drafts at 7:00, 3 days running |
| 9 | Later: memory | Search past threads so drafts can use what you said before (agentic RAG) | Unit 3 *Agentic RAG* pages | Optional |

Course home: huggingface.co/learn/agents-course. The LangGraph module also links the free **LangChain Academy** LangGraph course, which covers `interrupt`, checkpointers and memory in depth. Use it for phases 5 and 9.

## Google setup (phase 4, about 45 min, one time per account)

You have two separate Google Workspace accounts, so the simplest setup is **one Google Cloud project in each**, with the consent screen set to **Internal**. Internal apps don't need Google's review, and their sign-ins don't expire every 7 days the way "External, testing" ones do.

For each account (signed in as that address):

1. console.cloud.google.com → create a project (`inbox-agent-cove`, `inbox-agent-meridian`).
2. APIs & Services → Library → enable the **Gmail API**.
3. OAuth consent screen → User type **Internal** → app name → add the scope `https://www.googleapis.com/auth/gmail.modify`.
4. Credentials → Create → OAuth client ID → **Desktop app** → download the JSON as `secrets/credentials_cove.json` (or `_meridian`).
5. The first run opens a browser to sign in. That saves `secrets/token_cove.json`. **The `secrets/` folder is git-ignored.**

If Workspace blocks the app, open admin.google.com → Security → API controls and mark your own app as trusted. You're the admin of your own domains.

## Folder layout (where the code goes)

```
email_agent/
  email_agent.py        # phase 1 (stays as the course version)
  agent/
    graph.py            # the LangGraph graph (phase 2+)
    schemas.py          # Pydantic classification model
    prompts.py          # per-business prompts and categories
    gmail_client.py     # OAuth, fetch, label, create draft (NO send)
    store.py            # SQLite: emails, leads, follow-ups, approvals
    digest.py           # daily digest
  app.py                # Streamlit dashboard
  samples/              # fake emails only
  evals/                # labeled fake emails + accuracy script
  tests/                # includes test_no_send.py
  secrets/              # git-ignored: credentials and tokens
```

## Packages added along the way

| Phase | Packages |
|---|---|
| 2 | `pydantic` (already comes with LangChain) |
| 3 | `langfuse` |
| 4 | `google-api-python-client google-auth-oauthlib` |
| 5 | `langgraph-checkpoint-sqlite` |
| 6 | `streamlit` |
| 7 | `pandas` (CSV export) |
