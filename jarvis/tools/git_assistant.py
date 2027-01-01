from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Callable, Optional

import requests

from jarvis.config import APP_DIR


def _resolve_repo_dir(path: str = "") -> Path:
    raw = (path or "").strip().strip('"').strip("'")
    if raw:
        p = Path(os.path.expandvars(os.path.expanduser(raw)))
        if p.exists():
            return p
    return APP_DIR


def _run_git(repo_dir: Path, *args: str, timeout: int = 8) -> tuple[int, str]:
    res = subprocess.run(
        ["git", "-C", str(repo_dir), *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    return (res.returncode, (res.stdout or res.stderr or "").strip())


def git_status(path: str = "") -> str:
    repo = _resolve_repo_dir(path)
    code, out = _run_git(repo, "status", "--short", "--branch")
    if code != 0:
        return f"Not a git repository ({repo.name}): {out[:120]}"
    lines = [ln for ln in out.splitlines() if ln.strip()]
    branch = lines[0].lstrip("# ").strip() if lines else "unknown"
    changed = lines[1:]
    if not changed:
        return f"Branch {branch} is completely clean."
    return f"Branch {branch} has {len(changed)} changed file(s): " + ", ".join(c.strip() for c in changed[:5]) + "."


def git_diff_summary(path: str = "", llm_ask: Optional[Callable[[str], str]] = None) -> str:
    repo = _resolve_repo_dir(path)
    code, diff = _run_git(repo, "diff", "--stat")
    if code != 0:
        return f"Git diff failed: {diff[:120]}"
    if not diff.strip():
        return "No uncommitted changes right now."
    if llm_ask is not None:
        try:
            full_code, full_diff = _run_git(repo, "diff")
            sample = (full_diff if full_code == 0 else diff)[:3500]
            ans = (llm_ask(f"Summarize these git changes in 1-2 short spoken sentences:\n\n{sample}") or "").strip()
            if ans:
                return ans
        except Exception:
            pass
    last = diff.splitlines()[-1].strip()
    return f"Changes: {last}."


def github_repo_health(repo: str = "ganeshprajwaln/NOVA-AI-Assistant") -> str:
    slug = (repo or "ganeshprajwaln/NOVA-AI-Assistant").strip()
    if "/" not in slug:
        return "Provide repo as 'owner/name'."
    try:
        r_pr = requests.get(f"https://api.github.com/repos/{slug}/pulls?state=open&per_page=5", timeout=6.0)
        r_run = requests.get(f"https://api.github.com/repos/{slug}/actions/runs?per_page=1", timeout=6.0)
        prs = r_pr.json() if r_pr.status_code == 200 else []
        runs = (r_run.json().get("workflow_runs") or []) if r_run.status_code == 200 else []
        pr_cnt = len(prs) if isinstance(prs, list) else 0
        ci = str(runs[0].get("conclusion") or runs[0].get("status") or "unknown") if runs else "none"
        return f"{slug}: {pr_cnt} open PR(s), latest CI is {ci}."
    except Exception as exc:
        return f"Couldn't check GitHub status: {exc}"
