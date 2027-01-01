# Contributing to N.O.V.A.

Thanks for contributing!

## Local Setup
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m jarvis
```

## Guidelines
- Never commit API keys, emails, personal logs, `.db` files, or `%LOCALAPPDATA%\Jarvis\*`.
- Gate destructive/sending actions (`delete`, `send_email`, `clean_temp_files`, `install_update`) behind `requires_confirmation`.
- Run `python -m compileall jarvis launch_nova.pyw` before opening a PR.
- Keep new custom tools lightweight — see [`examples/hello_plugin.py`](examples/hello_plugin.py) for the drop-in plugin format.
