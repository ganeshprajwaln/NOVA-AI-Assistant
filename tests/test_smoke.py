"""Headless smoke tests for N.O.V.A. MK-VII (runs in CI with zero audio/GUI hardware)."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="nova_ci_")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Direct submodule imports catch circular import regressions immediately
import jarvis  # noqa: E402
from jarvis.config import JarvisConfig  # noqa: E402
from jarvis.core import updater  # noqa: E402
from jarvis.core.gemini_client import ollama_tools_to_gemini  # noqa: E402
from jarvis.tools import (  # noqa: E402
    backup,
    downloads_cleaner,
    git_assistant,
    journal,
    media_converter,
    smart_home,
    snippets,
    translator,
    undo,
    vision,
    window_layouts,
)
from jarvis.tools.habits_engine import HabitEngine
from jarvis.tools.registry import build_default_registry  # noqa: E402
from jarvis.tools.routines import RoutineManager  # noqa: E402
from jarvis.tools.shield_mode import ShieldModeManager  # noqa: E402
from jarvis.tools.teach_routine import RoutineTeacher  # noqa: E402
from jarvis.tools.window_memory import WindowMemoryTracker  # noqa: E402
from jarvis.voice.ambience import synthesize_soundscape  # noqa: E402


def main() -> None:
    cfg = JarvisConfig()
    rm = RoutineManager()
    rt = RoutineTeacher(rm)
    wm = WindowMemoryTracker()
    reg = build_default_registry(cfg, routines=rm, routine_teacher=rt, window_memory=wm)

    schemas = reg.ollama_schemas()
    decls = ollama_tools_to_gemini(schemas)[0]["functionDeclarations"]
    assert len(schemas) == len(decls), (len(schemas), len(decls))
    assert len(schemas) >= 160, f"Expected >=160 tools, got {len(schemas)}"

    # Confirm all destructive/outbound tools are confirmation-gated
    for name, args in [
        ("send_email", {"to": "a@b.com"}),
        ("clean_temp_files", {}),
        ("install_update", {}),
        ("restore_backup", {"backup_path": "x.nbak", "password": "secret"}),
    ]:
        assert reg.confirmation_message(name, args), f"Missing confirm gate on {name}"

    # Fast-paths
    for phrase, exp in [
        ("gpu status", "get_gpu_status"),
        ("list snippets", "list_snippets"),
        ("paste snippet greeting", "paste_snippet"),
        ("translate hello to french", "translate_text"),
        ("git status", "git_status"),
        ("check github", "github_repo_health"),
        ("run diagnostics", "run_diagnostics"),
        ("evening recap", "evening_recap"),
        ("gaming shield", "engage_shield"),
        ("shield off", "disengage_shield"),
        ("play rain", "start_ambience"),
        ("stop ambience", "stop_ambience"),
        ("start teaching routine study", "start_teaching_routine"),
        ("finish teaching", "finish_teaching_routine"),
    ]:
        fp = reg.match_fast_path(phrase)
        assert fp and fp[0] == exp, f"Fast path mismatch: {phrase!r} -> {fp}"

    # Encrypted backup roundtrip + wrong-password rejection
    sample = b"NOVA secret payload 12345"
    enc = backup.encrypt_bytes(sample, "StrongPass!9")
    assert enc != sample
    assert backup.decrypt_bytes(enc, "StrongPass!9") == sample
    try:
        backup.decrypt_bytes(enc, "WrongPass!9")
        raise AssertionError("Wrong password should raise ValueError")
    except ValueError:
        pass

    # Teach routine CRUD
    assert "Teaching mode active" in rt.start("ci demo")
    assert "step 1" in rt.add_step("open notepad")
    assert "Saved routine 'ci demo'" in rt.finish()
    assert rm.has_routine("ci demo")

    # Snippets CRUD
    assert "Saved" in snippets.save_snippet("sig", "Best regards, NOVA")
    assert "sig" in snippets.list_snippets()
    assert "Deleted" in snippets.delete_snippet("sig")

    # Shield mode save/restore
    overlay_events = []

    class _FakeNotif:
        enabled = True

    fn = _FakeNotif()
    sh = ShieldModeManager(on_overlay=lambda v: overlay_events.append(v), notification_watcher=fn)
    sh.engage("gaming")
    assert sh.active and fn.enabled is False and overlay_events[-1] is True
    sh.disengage()
    assert not sh.active and fn.enabled is True and overlay_events[-1] is False

    # Ambience synthesis
    wave = synthesize_soundscape("arc_hum", seconds=1.0)
    assert len(wave) == 24000 and float(abs(wave).max()) > 0.05

    # Translator helper
    assert translator.translate_text("hi", "French", llm_ask=lambda _: "bonjour", copy_to_clipboard=False) == "bonjour"

    # Wake-on-LAN & updater semver
    assert len(smart_home.build_magic_packet("AA:BB:CC:DD:EE:FF")) == 102
    assert updater._parse_version("v1.3.0") > updater._parse_version("v1.2.0")

    # Window memory privacy
    wm.record("Chrome", "Secrets - Incognito", ocr_text="hidden")
    assert "No screen memory matched" in wm.search("hidden")

    # Git assistant & vision regex sanity
    assert vision._DETAIL_RE.search("read the error code")
    assert git_assistant._resolve_repo_dir("") == Path(ROOT)
    assert downloads_cleaner._category_for(Path("clip.mp4")) == "Videos"

    # v1.4 tools sanity
    assert "No saved window layouts" in window_layouts.list_layouts()
    he = HabitEngine()
    for _ in range(3):
        he.record_app("discord", hour=20)
    assert "Discord" in he.suggest(hour=20)
    assert "Logged 250.00" in journal.log_expense(250, "food", "lunch")
    assert "250.00" in journal.expense_summary(7)
    assert "workout" in journal.log_habit("workout")
    assert "workout: 1x" in journal.habit_summary(7)
    # Image conversion roundtrip
    from PIL import Image

    tmp_img = Path(os.environ["LOCALAPPDATA"]) / "sample.png"
    Image.new("RGB", (16, 16), (0, 240, 255)).save(tmp_img)
    assert "sample.jpg" in media_converter.convert_image(str(tmp_img), "jpg")
    # v1.4 fast-paths
    for phrase, exp in [
        ("save layout coding", "save_layout"),
        ("load layout coding", "load_layout"),
        ("tech news", "get_news"),
        ("bitcoin price", "get_crypto_price"),
        ("stock nvda", "get_stock_price"),
        ("log 250 for lunch", "log_expense"),
        ("mark workout done", "log_habit"),
    ]:
        fp = reg.match_fast_path(phrase)
        assert fp and fp[0] == exp, f"v1.4 fast path mismatch: {phrase!r} -> {fp}"
    undo.GLOBAL_UNDO.clear()

    print(f"SMOKE_OK version={jarvis.__version__} tools={len(schemas)}")


if __name__ == "__main__":
    main()
