from __future__ import annotations

import os
import sys

# pythonw.exe sets sys.stdout / sys.stderr to None; redirect safely so libs (tqdm/hf_hub) never crash
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

try:
    import truststore

    truststore.inject_into_ssl()
except Exception:
    pass

from jarvis.config import JarvisConfig
from jarvis.ui.main_window import JarvisMainWindow

SINGLE_INSTANCE_KEY = "NOVA_Local_Tactical_Assistant_v1"


def main() -> int:
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("N.O.V.A.")

    # Single-instance guard: if already running, tell the running instance to show itself and exit
    probe = QLocalSocket()
    probe.connectToServer(SINGLE_INSTANCE_KEY)
    if probe.waitForConnected(250):
        probe.write(b"SHOW")
        probe.flush()
        probe.waitForBytesWritten(250)
        probe.disconnectFromServer()
        return 0

    QLocalServer.removeServer(SINGLE_INSTANCE_KEY)
    server = QLocalServer()
    server.listen(SINGLE_INSTANCE_KEY)

    config = JarvisConfig.load()

    # First-run setup wizard when someone installs N.O.V.A. without an API key yet
    from jarvis.core.gemini_client import resolve_gemini_key

    if (config.ai_provider or "gemini").lower() == "gemini" and not resolve_gemini_key(config.gemini_api_key):
        from jarvis.ui.setup_wizard import FirstRunSetupDialog

        wizard = FirstRunSetupDialog(config)
        wizard.exec()

    window = JarvisMainWindow(config)

    def _on_new_instance() -> None:
        conn = server.nextPendingConnection()
        if conn:
            conn.waitForReadyRead(100)
            conn.disconnectFromServer()
        window._restore_window()

    server.newConnection.connect(_on_new_instance)

    start_hidden = config.start_minimized_to_tray or ("--minimized" in sys.argv)
    if not start_hidden:
        window.show()
    else:
        window.tray.showMessage(
            "N.O.V.A.",
            f"Running quietly in the background. Say '{config.wake_word_phrase.title()}' anytime.",
            window.tray.MessageIcon.Information,
            2500,
        )

    code = app.exec()
    server.close()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
