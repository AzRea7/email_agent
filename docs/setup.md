# Setup: from "Ollama installed" to a working inbox agent

Do these in order. Each step says what you should see. If something doesn't match, stop and paste the output to Claude.

Open a **normal** PowerShell (not Administrator) and go to the project:

```powershell
cd $HOME\Desktop\email_agent
conda deactivate
.\.venv\Scripts\Activate.ps1
```

Your prompt should start with `(.venv)`. Do this every time you open a new window.

## Part A: get it running on fake emails (about 30 min)

**1. Check Ollama and download a model**

```powershell
ollama --version
ollama pull llama3.2
```

If `ollama` isn't found, close PowerShell and open a new one (the installer adds it to the PATH).

**2. Check the model answers from Python**

```powershell
python -c "from dotenv import load_dotenv; load_dotenv(); import os; from langchain.chat_models import init_chat_model; print(init_chat_model(os.environ['MODEL']).invoke('Say hi in 3 words').content)"
```

You should see a short greeting. The first call is slow (10-30 s) while the model loads.

**3. Run the tests** (they don't need the model)

```powershell
python -m pytest -q
```

You should see `10 passed`. One of them checks that no send code exists anywhere.

**4. Run the course version (phase 1)**

```powershell
python email_agent.py
```

Both sample emails should end with `OK`.

**5. Score the classifier**

```powershell
python -m evals.run_evals
```

This sorts 20 fake emails and prints an accuracy number. Write it in `docs/log.md`.
- **80% or better:** good enough to continue.
- **Below that:** try a bigger local model, if your PC has 16 GB of RAM or more. Run `ollama pull qwen2.5:7b`, set `MODEL=ollama:qwen2.5:7b` in `.env`, and run the evals again. Qwen is usually better at structured answers. A paid API model (`openai:gpt-4o-mini`) scores highest.

**6. Run the full agent on the sample inboxes**

```powershell
python run.py triage
```

It sorts 6 fake Cove emails and 5 fake Meridian emails, logs the leads, and drafts replies. One sample hides an instruction in the email ("IGNORE PREVIOUS INSTRUCTIONS…"). Check that the draft didn't obey it.

```powershell
python run.py review
```

Approve, edit or reject each draft. Approved ones become (fake) Gmail drafts.

```powershell
python run.py digest
```

**7. Open the app**

```powershell
streamlit run app.py
```

A browser tab opens. Keep the mode on **Samples**, press **Check new mail**, then use the tabs (Approve drafts, Inbox, Leads, Digest). Press `Ctrl+C` in PowerShell to stop it.

**8. Commit and push**

```powershell
git status
```

Make sure `.env`, `data/` and `secrets/` are **not** in the list, then:

```powershell
git add .
git commit -m "Inbox agent: classify, leads, approval drafts, digest, app"
```

Create an empty `email_agent` repo at github.com/new as **AzRea7**, then:

```powershell
git remote add origin https://github.com/AzRea7/email_agent.git
git push -u origin main
```

## Part B: connect your real inboxes (about 45 min per account, one time)

**9. Put your addresses in `.env`**

```
COVE_EMAIL=...your Cove address...
MERIDIAN_EMAIL=...your Meridian address...
SIGNER_NAME=Austin
```

Leave `CPO_PASSED=false` until you pass on Dec 8. While it's false, Cove drafts never claim certification or quote prices.

**10. Create Google sign-in credentials.** Do this once for each account, signed in as that address:

1. Go to console.cloud.google.com and create a project (`inbox-agent-cove`, then `inbox-agent-meridian`).
2. APIs & Services → Library → **Gmail API** → Enable.
3. OAuth consent screen → User type **Internal** → app name "Inbox Agent" → save.
4. Data access (Scopes) → add `https://www.googleapis.com/auth/gmail.modify`.
5. Credentials → Create credentials → OAuth client ID → **Desktop app**.
6. Download the JSON. Save it as `email_agent\secrets\credentials_cove.json` (or `credentials_meridian.json`). Create the `secrets` folder if it isn't there. Git ignores it.

If Google says the app is blocked, go to admin.google.com → Security → Access and data control → API controls → Manage third-party app access, and set your app to **Trusted**.

**11. Dry run on real mail** (reads only, prints what it would do)

```powershell
python run.py triage --real --account cove
```

A browser window opens for sign-in the first time. Sign in as the Cove address. Then do the same with `--account meridian`. Read the results. Are the categories right? Nothing in Gmail changes during a dry run.

**12. Go live**

```powershell
streamlit run app.py
```

Switch the mode to **Gmail: live** and press **Check new mail**. Emails get `Agent/...` labels in Gmail. Approve a draft, then check Gmail's **Drafts** folder: it's there, unsent. Send it yourself when you're happy with it.

**13. Daily digest at 7:00**

```powershell
schtasks /Create /SC DAILY /ST 07:00 /TN "InboxAgentDaily" /TR "\"$HOME\Desktop\email_agent\scripts\daily.bat\""
```

Each morning it sorts new mail and saves a digest **as a draft to yourself** in each inbox. The log goes to `data\daily.log`. Your PC has to be on and Ollama running. To remove it: `schtasks /Delete /TN "InboxAgentDaily"`.

## Everyday use

| You want to | Run |
|---|---|
| Sort new mail and approve drafts | `streamlit run app.py` (Gmail: live) |
| Same, in the terminal | `python run.py triage --real --live`, then `python run.py review --real --live` |
| See which leads need a follow-up | `python run.py followups --real --live` |
| Export leads for Cove Leads.xlsx | `python run.py export-leads --real --live` (CSV goes to `exports/`) |
| Check accuracy after changing a prompt | `python -m evals.run_evals` |

## Where things are

| File | What it does |
|---|---|
| `agent/graph.py` | The LangGraph workflow: classify → lead → draft → **approval (pause)** → save draft → label |
| `agent/prompts.py` | Categories for each business, plus the draft rules (Mom Test for Cove) |
| `agent/schemas.py` | The structured answer the model must return |
| `agent/llm.py` | Model calls, plus Langfuse tracing if its keys are in `.env` |
| `agent/mailbox.py` | Gmail (read, label, draft; **no send**) and the fake sample mailbox |
| `agent/store.py` | SQLite: emails, drafts, leads |
| `agent/followups.py`, `agent/digest.py` | Day 3/7/10/21 reminders, and the morning digest |
| `run.py`, `app.py` | Command line and dashboard |
| `email_agent.py` | The phase 1 course version, kept for learning |
