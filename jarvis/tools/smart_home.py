from __future__ import annotations

import json
import re
import socket
from typing import Dict, List, Optional

import requests

from jarvis.config import DATA_DIR, JarvisConfig

WOL_DEVICES_PATH = DATA_DIR / "wol_devices.json"
_MAC_RE = re.compile(r"^[0-9a-fA-F]{2}(?:[:\-]?[0-9a-fA-F]{2}){5}$")


def normalize_mac(raw: str) -> Optional[str]:
    clean = (raw or "").strip()
    if not _MAC_RE.match(clean):
        return None
    hex_only = re.sub(r"[:\-]", "", clean).upper()
    return ":".join(hex_only[i : i + 2] for i in range(0, 12, 2))


def _load_wol() -> Dict[str, str]:
    try:
        if WOL_DEVICES_PATH.exists():
            data = json.loads(WOL_DEVICES_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {str(k).lower(): str(v) for k, v in data.items()}
    except Exception:
        pass
    return {}


def _save_wol(devices: Dict[str, str]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    WOL_DEVICES_PATH.write_text(json.dumps(devices, indent=2), encoding="utf-8")


def save_wol_device(name: str, mac: str) -> str:
    clean_name = (name or "").strip().lower()
    norm = normalize_mac(mac)
    if not clean_name:
        return "Please give the device a name."
    if norm is None:
        return f"Invalid MAC address '{mac}'. Use format AA:BB:CC:DD:EE:FF."
    devices = _load_wol()
    devices[clean_name] = norm
    _save_wol(devices)
    return f"Saved Wake-on-LAN device '{clean_name}' ({norm})."


def list_wol_devices() -> str:
    devices = _load_wol()
    if not devices:
        return "No Wake-on-LAN devices saved yet."
    return "WOL devices: " + ", ".join(f"{k} ({v})" for k, v in sorted(devices.items())) + "."


def build_magic_packet(mac: str) -> bytes:
    norm = normalize_mac(mac)
    if norm is None:
        raise ValueError(f"Invalid MAC address: {mac}")
    raw = bytes.fromhex(norm.replace(":", ""))
    return b"\xff" * 6 + raw * 16


def send_wake_on_lan(name_or_mac: str, broadcast: str = "255.255.255.255", port: int = 9) -> str:
    key = (name_or_mac or "").strip().lower()
    mac = normalize_mac(key)
    label = key
    if mac is None:
        devices = _load_wol()
        mac = devices.get(key)
        if mac is None:
            for k, v in devices.items():
                if key and key in k:
                    label, mac = k, v
                    break
    if mac is None:
        return f"Couldn't find Wake-on-LAN device '{name_or_mac}'. Save it first with its MAC address."
    try:
        packet = build_magic_packet(mac)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.sendto(packet, (broadcast or "255.255.255.255", int(port)))
        return f"Sent Wake-on-LAN packet to {label} ({mac}), sir."
    except Exception as exc:
        return f"Wake-on-LAN failed: {exc}"


# ---------- Home Assistant REST API ----------

def _ha_headers(config: JarvisConfig) -> Optional[tuple[str, Dict[str, str]]]:
    base = (getattr(config, "home_assistant_url", "") or "").strip().rstrip("/")
    tok = (getattr(config, "home_assistant_token", "") or "").strip()
    if not base or not tok:
        return None
    return (base, {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"})


def ha_list_devices(config: JarvisConfig, domain: str = "") -> str:
    conn = _ha_headers(config)
    if conn is None:
        return "Home Assistant isn't connected yet. Add your URL and Long-Lived Token in Settings -> Integrations."
    base, headers = conn
    dom = (domain or "").strip().lower()
    try:
        r = requests.get(f"{base}/api/states", headers=headers, timeout=6.0)
        r.raise_for_status()
        items = r.json()
        if not isinstance(items, list):
            return "Unexpected response from Home Assistant."
        allowed = {dom} if dom else {"light", "switch", "fan", "scene", "script", "media_player"}
        found: List[str] = []
        for it in items:
            eid = str(it.get("entity_id") or "")
            if "." not in eid or eid.split(".", 1)[0] not in allowed:
                continue
            attrs = it.get("attributes") or {}
            fname = str(attrs.get("friendly_name") or eid)
            state = str(it.get("state") or "")
            found.append(f"{fname} ({state})")
            if len(found) >= 10:
                break
        if not found:
            return "No matching smart home devices found."
        return "Devices: " + ", ".join(found) + "."
    except Exception as exc:
        return f"Home Assistant lookup failed: {exc}"


def ha_control_device(config: JarvisConfig, device_or_entity: str, action: str = "toggle") -> str:
    conn = _ha_headers(config)
    if conn is None:
        return "Home Assistant isn't connected yet. Add your URL and Long-Lived Token in Settings -> Integrations."
    base, headers = conn
    query = (device_or_entity or "").strip().lower()
    act = (action or "toggle").strip().lower().replace(" ", "_")
    svc_map = {
        "on": "turn_on",
        "turn_on": "turn_on",
        "enable": "turn_on",
        "off": "turn_off",
        "turn_off": "turn_off",
        "disable": "turn_off",
        "toggle": "toggle",
    }
    service = svc_map.get(act, "toggle")
    try:
        entity_id = query if "." in query else ""
        friendly = device_or_entity
        if not entity_id:
            r = requests.get(f"{base}/api/states", headers=headers, timeout=6.0)
            r.raise_for_status()
            for it in r.json():
                eid = str(it.get("entity_id") or "")
                fname = str((it.get("attributes") or {}).get("friendly_name") or "").lower()
                if query == fname or (query and query in fname) or (query and query in eid.lower()):
                    entity_id = eid
                    friendly = str((it.get("attributes") or {}).get("friendly_name") or eid)
                    break
        if not entity_id:
            return f"Couldn't find smart home device '{device_or_entity}'."
        domain = entity_id.split(".", 1)[0]
        if domain in {"scene", "script"}:
            service = "turn_on"
        resp = requests.post(
            f"{base}/api/services/{domain}/{service}",
            headers=headers,
            json={"entity_id": entity_id},
            timeout=6.0,
        )
        resp.raise_for_status()
        verb = {"turn_on": "Turned on", "turn_off": "Turned off", "toggle": "Toggled"}.get(service, "Updated")
        return f"{verb} {friendly}, sir."
    except Exception as exc:
        return f"Smart home control failed: {exc}"
