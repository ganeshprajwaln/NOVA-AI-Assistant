# Security Policy

## Reporting a Vulnerability

If you discover a security issue in **N.O.V.A.**, please **do not** open a public issue with exploit details.

Instead, report it privately via **GitHub Private Vulnerability Reporting** (`Security` tab → `Report a vulnerability` on this repository).

## Security Design Notes
- All API keys (`gemini_api_key`, `home_assistant_token`, Gmail App Password), notes, voiceprints, screen-time databases, and logs stay strictly local under `%LOCALAPPDATA%\Jarvis\`.
- Destructive or outbound actions (`shutdown`, `restart`, `empty_recycle_bin`, `close_app`, `run_shell_command`, `kill_process`, `delete_file`, `send_email`, `clean_temp_files`, `install_update`) require explicit confirmation before executing.
- Never commit `.env` files, `config.json`, `*.db`, `*.log`, or any API keys to Git.
