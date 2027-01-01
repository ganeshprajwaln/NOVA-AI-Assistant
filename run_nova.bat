@echo off
title N.O.V.A.
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" -m jarvis
) else if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -m jarvis
) else (
    python -m jarvis
)
