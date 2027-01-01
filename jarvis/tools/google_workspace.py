from __future__ import annotations

import email
import imaplib
import json
import re
import smtplib
import uuid
from datetime import datetime, timedelta, timezone
from email.header import decode_header
from email.message import EmailMessage
from typing import Dict, List, Tuple

import requests

from jarvis.config import DATA_DIR, JarvisConfig
from jarvis.tools.productivity import parse_reminder_time

DRAFTS_PATH = DATA_DIR / "email_drafts.json"
LOCAL_EVENTS_PATH = DATA_DIR / "local_events.json"
EVENTS_ICS_DIR = DATA_DIR / "events"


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


def draft_email(to: str, subject: str, body: str, config: JarvisConfig | None = None) -> str:
    recipient = (to or "").strip()
    subj = (subject or "(no subject)").strip()
    content = (body or "").strip()
    if not recipient or "@" not in recipient:
        return "Please provide a valid recipient email address."
    entry: Dict[str, str] = {
        "id": uuid.uuid4().hex[:6],
        "to": recipient,
        "subject": subj,
        "body": content,
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    drafts: List[Dict[str, str]] = []
    if DRAFTS_PATH.exists():
        try:
            loaded = json.loads(DRAFTS_PATH.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                drafts = loaded
        except Exception:
            pass
    drafts.append(entry)
    DRAFTS_PATH.write_text(json.dumps(drafts[-25:], indent=2), encoding="utf-8")

    # Best-effort IMAP Drafts sync if Gmail is configured
    if config and config.gmail_address.strip() and config.gmail_app_password.strip():
        try:
            msg = EmailMessage()
            msg["From"] = config.gmail_address.strip()
            msg["To"] = recipient
            msg["Subject"] = subj
            msg.set_content(content)
            pw = config.gmail_app_password.strip().replace(" ", "")
            with imaplib.IMAP4_SSL("imap.gmail.com", 993) as imap:
                imap.login(config.gmail_address.strip(), pw)
                imap.append('"[Gmail]/Drafts"', "", None, msg.as_bytes())
            return f"Draft saved to Gmail Drafts for {recipient}."
        except Exception:
            pass
    return f"Email draft saved locally for {recipient} (subject: '{subj}')."


def send_email(config: JarvisConfig, to: str, subject: str, body: str) -> str:
    user = (config.gmail_address or "").strip()
    pw = (config.gmail_app_password or "").strip().replace(" ", "")
    if not user or not pw:
        return "Gmail isn't connected yet. Add your Gmail address and App Password in Settings -> Integrations."
    recipient = (to or "").strip()
    if not recipient or "@" not in recipient:
        return "Please provide a valid recipient email address."
    try:
        msg = EmailMessage()
        msg["From"] = user
        msg["To"] = recipient
        msg["Subject"] = (subject or "(no subject)").strip()
        msg.set_content((body or "").strip())
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=15) as smtp:
            smtp.login(user, pw)
            smtp.send_message(msg)
        return f"Email sent to {recipient}, sir."
    except Exception as exc:
        return f"Failed to send email: {exc}"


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


def _load_local_events() -> List[Dict[str, str]]:
    try:
        if LOCAL_EVENTS_PATH.exists():
            data = json.loads(LOCAL_EVENTS_PATH.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return data
    except Exception:
        pass
    return []


def add_calendar_event(title: str, when: str, duration_minutes: int = 60, description: str = "") -> str:
    clean_title = (title or "").strip()
    if not clean_title:
        return "Please give the calendar event a title."
    start_dt = parse_reminder_time(when)
    if start_dt is None:
        # Try ISO / YYYY-MM-DD HH:MM fallback
        for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d"):
            try:
                start_dt = datetime.strptime((when or "").strip(), fmt)
                break
            except ValueError:
                continue
    if start_dt is None:
        return f"Couldn't understand event time '{when}'. Try 'at 5 pm', 'in 2 hours', or '2027-01-05 14:30'."

    dur = max(10, min(1440, int(duration_minutes)))
    end_dt = start_dt + timedelta(minutes=dur)
    eid = uuid.uuid4().hex[:8]
    entry = {
        "id": eid,
        "title": clean_title,
        "start": start_dt.isoformat(timespec="minutes"),
        "end": end_dt.isoformat(timespec="minutes"),
        "description": (description or "").strip(),
    }
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    events = _load_local_events()
    events.append(entry)
    LOCAL_EVENTS_PATH.write_text(json.dumps(events, indent=2), encoding="utf-8")

    # Export valid .ics file for importing into Google/Outlook Calendar if desired
    try:
        EVENTS_ICS_DIR.mkdir(parents=True, exist_ok=True)
        ics_path = EVENTS_ICS_DIR / f"{eid}.ics"
        fmt_utc = "%Y%m%dT%H%M%SZ"
        s_utc = start_dt.astimezone(timezone.utc).strftime(fmt_utc)
        e_utc = end_dt.astimezone(timezone.utc).strftime(fmt_utc)
        ics = "\r\n".join(
            [
                "BEGIN:VCALENDAR",
                "VERSION:2.0",
                "PRODID:-//NOVA//Assistant//EN",
                "BEGIN:VEVENT",
                f"UID:{eid}@nova-local",
                f"DTSTART:{s_utc}",
                f"DTEND:{e_utc}",
                f"SUMMARY:{clean_title}",
                f"DESCRIPTION:{entry['description']}",
                "END:VEVENT",
                "END:VCALENDAR",
                "",
            ]
        )
        ics_path.write_text(ics, encoding="utf-8")
    except Exception:
        pass

    label_dt = start_dt.strftime("%a %b %d, %I:%M %p").replace(" 0", " ")
    return f"Added event '{clean_title}' for {label_dt}."


def get_upcoming_events(config: JarvisConfig, limit: int = 5) -> str:
    now = datetime.now()
    events: List[Tuple[datetime, str]] = []

    # Local events added via N.O.V.A.
    for ev in _load_local_events():
        try:
            dt = datetime.fromisoformat(str(ev.get("start", "")))
            if dt >= now:
                events.append((dt, str(ev.get("title", "Event"))[:36]))
        except Exception:
            continue

    # Optional remote Google Calendar private iCal (.ics) feed
    url = (config.calendar_ics_url or "").strip()
    if url:
        try:
            r = requests.get(url, timeout=10.0)
            r.raise_for_status()
            blocks = re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", r.text, re.DOTALL)
            for blk in blocks:
                m_start = re.search(r"DTSTART[^:]*:([^\r\n]+)", blk)
                m_sum = re.search(r"SUMMARY:([^\r\n]+)", blk)
                if not m_start or not m_sum:
                    continue
                dt = _parse_ics_dt(m_start.group(1))
                if dt and dt >= now:
                    events.append((dt, m_sum.group(1).strip()[:36]))
        except Exception as exc:
            if not events:
                return f"Calendar fetch failed: {exc}"
    elif not events:
        return "No local events scheduled. Paste a Google Calendar .ics URL in Settings to sync remote events."

    events.sort(key=lambda x: x[0])
    if not events:
        return "No upcoming events found, sir."
    parts = [f"{title} ({dt.strftime('%a %I:%M %p').lstrip('0')})" for dt, title in events[:limit]]
    return "Upcoming: " + "; ".join(parts) + "."
