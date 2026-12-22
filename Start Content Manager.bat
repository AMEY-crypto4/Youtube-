@echo off
rem Double-click on Windows. Sets things up the first time, then opens the content manager.
cd /d "%~dp0"
if not exist .venv ( python -m venv .venv && .venv\Scripts\pip install -q -r requirements.txt )
.venv\Scripts\python -m autopilot manage serve
