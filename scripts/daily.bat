@echo off
REM Daily run for Windows Task Scheduler: sort new mail, then save the digest as a draft to yourself.
REM Labels are applied for real; reply drafts still wait for your approval in the app. Nothing is ever sent.
cd /d "%~dp0.."
if not exist data mkdir data
".venv\Scripts\python.exe" run.py triage --real --live >> data\daily.log 2>&1
".venv\Scripts\python.exe" run.py digest --real --live >> data\daily.log 2>&1
