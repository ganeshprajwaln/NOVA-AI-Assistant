from __future__ import annotations

import hashlib
import hmac
import io
import os
import secrets
import zipfile
from datetime import datetime
from pathlib import Path

from jarvis.config import DATA_DIR

_MAGIC = b"NOVABAK1"
_SALT_LEN = 16
_NONCE_LEN = 16
_MAC_LEN = 32
_ITERS = 150_000
_SKIP_NAMES = {"models", "updates", "__pycache__", "backups"}


def _derive_keys(password: str, salt: bytes) -> tuple[bytes, bytes]:
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _ITERS, dklen=64)
    return dk[:32], dk[32:]


def _keystream_xor(data: bytes, enc_key: bytes, nonce: bytes) -> bytes:
    out = bytearray(len(data))
    block_idx = 0
    pos = 0
    while pos < len(data):
        ctr = block_idx.to_bytes(8, "big")
        pad = hashlib.sha256(enc_key + nonce + ctr).digest()
        chunk = data[pos : pos + 32]
        for i, b in enumerate(chunk):
            out[pos + i] = b ^ pad[i]
        pos += len(chunk)
        block_idx += 1
    return bytes(out)


def encrypt_bytes(plaintext: bytes, password: str) -> bytes:
    salt = secrets.token_bytes(_SALT_LEN)
    nonce = secrets.token_bytes(_NONCE_LEN)
    enc_key, mac_key = _derive_keys(password, salt)
    ct = _keystream_xor(plaintext, enc_key, nonce)
    body = _MAGIC + salt + nonce + ct
    tag = hmac.new(mac_key, body, hashlib.sha256).digest()
    return body + tag


def decrypt_bytes(blob: bytes, password: str) -> bytes:
    min_len = len(_MAGIC) + _SALT_LEN + _NONCE_LEN + _MAC_LEN
    if len(blob) < min_len or blob[: len(_MAGIC)] != _MAGIC:
        raise ValueError("Invalid N.O.V.A. backup file format.")
    body = blob[:-_MAC_LEN]
    tag = blob[-_MAC_LEN:]
    salt = body[len(_MAGIC) : len(_MAGIC) + _SALT_LEN]
    nonce = body[len(_MAGIC) + _SALT_LEN : len(_MAGIC) + _SALT_LEN + _NONCE_LEN]
    ct = body[len(_MAGIC) + _SALT_LEN + _NONCE_LEN :]
    enc_key, mac_key = _derive_keys(password, salt)
    expected = hmac.new(mac_key, body, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected):
        raise ValueError("Wrong password or corrupted backup file.")
    return _keystream_xor(ct, enc_key, nonce)


def export_encrypted_backup(password: str, out_path: str = "") -> str:
    pw = (password or "").strip()
    if len(pw) < 6:
        return "Choose a backup password of at least 6 characters."
    buf = io.BytesIO()
    count = 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        if DATA_DIR.exists():
            for root, dirs, files in os.walk(DATA_DIR):
                dirs[:] = [d for d in dirs if d not in _SKIP_NAMES]
                for fn in files:
                    if fn.endswith((".log", ".nbak")):
                        continue
                    p = Path(root) / fn
                    rel = p.relative_to(DATA_DIR)
                    try:
                        zf.write(p, str(rel))
                        count += 1
                    except Exception:
                        continue
    if count == 0:
        return "Nothing to back up yet."
    enc = encrypt_bytes(buf.getvalue(), pw)
    if out_path.strip():
        dest = Path(os.path.expandvars(os.path.expanduser(out_path.strip())))
    else:
        bdir = DATA_DIR / "backups"
        bdir.mkdir(parents=True, exist_ok=True)
        dest = bdir / f"nova_backup_{datetime.now().strftime('%Y-%m-%d_%H-%M')}.nbak"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(enc)
    return f"Encrypted backup saved ({count} file(s), {len(enc) // 1024} KB)."


def restore_encrypted_backup(backup_path: str, password: str) -> str:
    p = Path(os.path.expandvars(os.path.expanduser((backup_path or "").strip())))
    if not p.exists():
        return f"Backup file not found: {p.name}"
    try:
        raw = decrypt_bytes(p.read_bytes(), password)
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        base = DATA_DIR.resolve()
        restored = 0
        with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
            for member in zf.namelist():
                target = (base / member).resolve()
                if not str(target).startswith(str(base)):
                    return "Blocked unsafe path inside backup archive."
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(zf.read(member))
                restored += 1
        return f"Restored {restored} file(s) from encrypted backup. Restart N.O.V.A. to reload everything."
    except Exception as exc:
        return f"Restore failed: {exc}"
