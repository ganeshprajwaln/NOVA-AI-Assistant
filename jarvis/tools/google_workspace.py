from __future__ import annotations

import email
import imaplib
import re
from datetime import datetime, timezone
from email.header import decode_header
from typing import List, Tuple

import requests

from jarvis.config import JarvisConfig


def _decode_subject(raw: str) -> str:
    try:
        parts = decode_header(raw or "")
        out = []
        for chunk, enc in parts:
            if isinstance(chunk, bytes):
                out.append(chunk.decode(enc or "utf-8", errors="ignore"))
            else:
                out.append(str(chunk))
        return "".join(out).strip()
    except Exception:
        return str(raw or "")


def check_emails(config: JarvisConfig, limit: int = 4) -> str:
    user = (config.gmail_address or "").strip()
    pw = (config.gmail_app_password or "").strip().replace(" ", "")
    if not user or not pw:
        return "Gmail isn't connected yet. Add your Gmail address and App Password in Settings -> Integrations."
    try:
        with imaplib.IMAP4_SSL("imap.gmail.com", 993) as imap:
            imap.login(user, pw)
            imap.select("INBOX", readonly=True)
            status, data = imap.search(None, "UNSEEN")
            if status != "OK":
                return "Couldn't search your inbox."
            ids = (data[0] or b"").split()
            if not ids:
                return "No unread emails, sir."
            recent = ids[-max(1, min(8, int(limit))):]
            summaries: List[str] = []
            for eid in reversed(recent):
                st, msg_data = imap.fetch(eid, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT)])")
                if st != "OK" or not msg_data or not isinstance(msg_data[0], tuple):
                    continue
                msg = email.message_from_bytes(msg_data[0][1])
                sender = _decode_subject(msg.get("From", "Unknown")).split("<")[0].strip().strip('"')
                subj = _decode_subject(msg.get("Subject", "(no subject)"))[:38]
                summaries.append(f"{sender}: {subj}")
            return f"{len(ids)} unread. Latest: " + " | ".join(summaries) + "."
    except Exception as exc:
        return f"Gmail check failed: {exc}"


def _parse_ics_dt(val: str) -> datetime | None:
    raw = val.strip().split(":")[-1]
    for fmt in ("%Y%m%dT%H%M%SZ", "%Y%m%dT%H%M%S", "%Y%m%d"):
        try:
            dt = datetime.strptime(raw, fmt)
            if fmt.endswith("Z"):
                return dt.replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None)
            return dt
        except ValueError:
            continue
    return None


def get_upcoming_events(config: JarvisConfig, limit: int = 4) -> str:
    url = (config.calendar_ics_url or "").strip()
    if not url:
        return "Calendar isn't connected yet. Paste your Google Calendar private iCal (.ics) URL in Settings -> Integrations."
    try:
        r = requests.get(url, timeout=10.0)
        r.raise_for_status()
        text = r.text
        blocks = re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", text, re.DOTALL)
        now = datetime.now()
        events: List[Tuple[datetime, str]] = []
        for blk in blocks:
            m_start = re.search(r"DTSTART[^:]*:([^\r\n]+)", blk)
            m_sum = re.search(r"SUMMARY:([^\r\n]+)", blk)
            if not m_start or not m_sum:
                continue
            dt = _parse_ics_dt(m_start.group(1))
            if dt and dt >= now:
                events.append((dt, m_sum.group(1).strip()[:36]))
        events.sort(key=lambda x: x[0])
        if not events:
            return "No upcoming events found, sir."
        parts = [f"{title} ({dt.strftime('%a %I:%M %p').lstrip('0')})" for dt, title in events[:limit]]
        return "Upcoming: " + "; ".join(parts) + "."
    except Exception as exc:
        return f"Calendar fetch failed: {exc}"
