from __future__ import annotations

import hmac
import json
import secrets
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable, Dict, Optional

_MOBILE_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>N.O.V.A. Remote</title>
<style>
  * { box-sizing: border-box; }
  body { margin: 0; font-family: ui-monospace, Consolas, monospace; background: #040b16; color: #e6fcff; padding: 18px; }
  .card { max-width: 460px; margin: 0 auto; background: #071428; border: 1px solid rgba(0,240,255,.35); border-radius: 14px; padding: 18px; box-shadow: 0 0 30px rgba(0,240,255,.08); }
  h1 { margin: 0 0 4px; font-size: 20px; letter-spacing: 3px; color: #00f0ff; }
  .sub { font-size: 11px; color: #7dd3fc; margin-bottom: 14px; }
  input, button { font-family: inherit; border-radius: 8px; border: 1px solid rgba(0,240,255,.4); background: #041021; color: #e6fcff; padding: 11px 12px; font-size: 14px; }
  input { width: 100%; margin-bottom: 10px; }
  button { cursor: pointer; font-weight: 700; }
  button.primary { background: #00b8d9; color: #02101d; border-color: #00f0ff; width: 100%; }
  .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 12px; }
  .stats { display: flex; justify-content: space-between; font-size: 12px; color: #94d2e8; margin: 12px 0; padding: 10px; border-radius: 8px; background: #041021; }
  #log { margin-top: 12px; font-size: 12px; color: #a5f3fc; min-height: 36px; white-space: pre-wrap; }
</style>
</head>
<body>
<div class="card">
  <h1>N.O.V.A.</h1>
  <div class="sub">LOCAL WI-FI REMOTE · PIN PROTECTED</div>
  <input id="pin" type="password" placeholder="Enter 6-digit PIN" />
  <div class="stats" id="stats">CPU --% · RAM --% · Timers --</div>
  <input id="cmd" type="text" placeholder="Type a command (e.g. mute audio)" />
  <button class="primary" onclick="sendCmd()">SEND COMMAND</button>
  <div class="grid">
    <button onclick="quick('pause music')">Play / Pause</button>
    <button onclick="quick('mute audio')">Mute</button>
    <button onclick="quick('volume down')">Vol -</button>
    <button onclick="quick('volume up')">Vol +</button>
    <button onclick="quick('take screenshot')">Screenshot</button>
    <button onclick="quick('lock screen')">Lock PC</button>
  </div>
  <div id="log">Ready.</div>
</div>
<script>
const pinEl = document.getElementById('pin');
pinEl.value = localStorage.getItem('nova_pin') || '';
pinEl.addEventListener('change', () => localStorage.setItem('nova_pin', pinEl.value.trim()));
async function req(path, opts = {}) {
  const pin = pinEl.value.trim();
  const headers = Object.assign({'X-NOVA-PIN': pin, 'Content-Type': 'application/json'}, opts.headers || {});
  const r = await fetch(path, Object.assign({}, opts, {headers}));
  if (r.status === 401) throw new Error('Invalid PIN');
  return r.json();
}
async function sendCmd() {
  const txt = document.getElementById('cmd').value.trim();
  if (!txt) return;
  document.getElementById('cmd').value = '';
  await quick(txt);
}
async function quick(text) {
  const log = document.getElementById('log');
  try {
    const res = await req('/api/command', {method: 'POST', body: JSON.stringify({text})});
    log.textContent = res.message || 'Sent.';
  } catch (e) { log.textContent = e.message; }
}
async function poll() {
  if (!pinEl.value.trim()) return;
  try {
    const s = await req('/api/status');
    document.getElementById('stats').textContent = `CPU ${s.cpu}% · RAM ${s.ram}% · Timers ${s.timers}`;
  } catch (_) {}
}
setInterval(poll, 3500);
</script>
</body>
</html>
"""


def _local_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


class PhoneRemoteServer:
    """PIN-protected local Wi-Fi web remote for N.O.V.A. (opt-in, zero cloud)."""

    def __init__(
        self,
        on_command: Optional[Callable[[str], None]] = None,
        get_status: Optional[Callable[[], Dict[str, object]]] = None,
        port: int = 8765,
    ) -> None:
        self.on_command = on_command
        self.get_status = get_status
        self.port = int(port)
        self.pin = f"{secrets.randbelow(900000) + 100000}"
        self._server: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None

    @property
    def running(self) -> bool:
        return self._server is not None

    def url(self) -> str:
        return f"http://{_local_ip()}:{self.port}"

    def _authorized(self, headers) -> bool:
        given = str(headers.get("X-NOVA-PIN") or "").strip()
        return bool(given) and hmac.compare_digest(given, self.pin)

    def start(self) -> str:
        if self._server is not None:
            return f"Phone remote already running at {self.url()} (PIN: {self.pin})."
        self.pin = f"{secrets.randbelow(900000) + 100000}"
        owner = self

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args) -> None:
                pass

            def _send_json(self, code: int, obj: dict) -> None:
                raw = json.dumps(obj).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self) -> None:
                if self.path in ("/", "/index.html"):
                    raw = _MOBILE_HTML.encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                    return
                if self.path == "/api/status":
                    if not owner._authorized(self.headers):
                        self._send_json(401, {"error": "Unauthorized"})
                        return
                    data = owner.get_status() if owner.get_status else {"cpu": 0, "ram": 0, "timers": 0}
                    self._send_json(200, data)
                    return
                self._send_json(404, {"error": "Not found"})

            def do_POST(self) -> None:
                if self.path != "/api/command":
                    self._send_json(404, {"error": "Not found"})
                    return
                if not owner._authorized(self.headers):
                    self._send_json(401, {"error": "Unauthorized"})
                    return
                length = min(4096, int(self.headers.get("Content-Length") or "0"))
                try:
                    payload = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
                except Exception:
                    self._send_json(400, {"error": "Invalid JSON"})
                    return
                text = str(payload.get("text") or "").strip()
                if not text:
                    self._send_json(400, {"error": "Empty command"})
                    return
                if owner.on_command:
                    owner.on_command(text)
                self._send_json(200, {"message": f"Sent: {text}"})

        try:
            self._server = ThreadingHTTPServer(("0.0.0.0", self.port), _Handler)
            self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
            self._thread.start()
            return f"Phone remote active at {self.url()} with PIN {self.pin}."
        except Exception as exc:
            self._server = None
            return f"Couldn't start phone remote: {exc}"

    def stop(self) -> str:
        if self._server is None:
            return "Phone remote isn't running."
        try:
            self._server.shutdown()
            self._server.server_close()
        except Exception:
            pass
        self._server = None
        self._thread = None
        return "Phone remote stopped."

    def status(self) -> str:
        if self._server is None:
            return "Phone remote is off. Say 'start phone remote' to enable it."
        return f"Phone remote active at {self.url()} (PIN: {self.pin})."
