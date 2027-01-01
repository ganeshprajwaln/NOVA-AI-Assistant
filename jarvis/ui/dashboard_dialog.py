from __future__ import annotations

from typing import Callable

from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from jarvis.tools.automations import AutomationManager
from jarvis.tools.jarvis_extras import MemoryManager
from jarvis.tools.productivity import ProductivityManager
from jarvis.tools.routines import RoutineManager
from jarvis.tools.shortcuts import ShortcutManager


class DashboardDialog(QDialog):
    """Stark Holographic Command Center for managing Routines, Automations, Notes, Memories & Shortcuts."""

    def __init__(
        self,
        routines: RoutineManager,
        automations: AutomationManager,
        productivity: ProductivityManager,
        memories: MemoryManager,
        shortcuts: ShortcutManager,
        on_run_command: Callable[[str], None],
        parent: QWidget | None = None,
        app_triggers=None,
        clipboard_history=None,
        speaker_lock=None,
        phone_remote=None,
        screen_time=None,
        plugin_manager=None,
    ) -> None:
        super().__init__(parent)
        self.routines = routines
        self.automations = automations
        self.productivity = productivity
        self.memories = memories
        self.shortcuts = shortcuts
        self.on_run_command = on_run_command
        self.app_triggers = app_triggers
        self.clipboard_history = clipboard_history
        self.speaker_lock = speaker_lock
        self.phone_remote = phone_remote
        self.screen_time = screen_time
        self.plugin_manager = plugin_manager

        self.setWindowTitle("N.O.V.A. — Command Center")
        self.resize(780, 540)
        self.setStyleSheet(
            """
            QDialog { background-color: #050d1a; color: #e0faff; }
            QTabWidget::pane { border: 1px solid rgba(0,229,255,90); border-radius: 6px; background-color: #071326; padding: 8px; }
            QTabBar::tab { background-color: #050d1a; color: #67e8f9; padding: 7px 14px; font-family: Consolas, monospace; font-size: 11px; font-weight: 700; border-top-left-radius: 5px; border-top-right-radius: 5px; margin-right: 3px; }
            QTabBar::tab:selected { background-color: #071326; color: #00e5ff; border: 1px solid rgba(0,229,255,90); border-bottom: none; }
            QListWidget, QPlainTextEdit, QLineEdit {
                background-color: #040b16; color: #e0faff; border: 1px solid rgba(0,229,255,70); border-radius: 5px; padding: 5px; font-size: 12px;
            }
            QPushButton {
                background-color: rgba(0,229,255,28); color: #a5f3fc; border: 1px solid rgba(0,229,255,110);
                border-radius: 5px; padding: 6px 12px; font-family: Consolas, monospace; font-size: 11px; font-weight: 700;
            }
            QPushButton:hover { background-color: rgba(0,229,255,70); color: #ffffff; }
            QPushButton#Primary { background-color: #00b8d9; color: #03101d; border-color: #00e5ff; }
            QPushButton#Danger { background-color: rgba(255,59,92,40); color: #ff8fa3; border-color: rgba(255,59,92,140); }
            QLabel { color: #94d2e8; font-size: 11px; }
            """
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)

        tabs = QTabWidget()
        tabs.addTab(self._build_routines_tab(), "ROUTINES")
        tabs.addTab(self._build_automations_tab(), "AUTOMATIONS")
        tabs.addTab(self._build_timers_tab(), "TIMERS && FOCUS")
        tabs.addTab(self._build_triggers_tab(), "TRIGGERS")
        tabs.addTab(self._build_clipboard_tab(), "CLIPBOARD")
        tabs.addTab(self._build_notes_memory_tab(), "NOTES && MEMORY")
        tabs.addTab(self._build_shortcuts_tab(), "SHORTCUTS")
        tabs.addTab(self._build_system_plugins_tab(), "SYSTEM")
        root.addWidget(tabs)

        close_row = QHBoxLayout()
        close_row.addStretch()
        close_btn = QPushButton("CLOSE")
        close_btn.clicked.connect(self.accept)
        close_row.addWidget(close_btn)
        root.addLayout(close_row)

    # ---------- Routines ----------

    def _build_routines_tab(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)

        left = QVBoxLayout()
        self.r_list = QListWidget()
        self.r_list.currentTextChanged.connect(self._on_routine_selected)
        left.addWidget(self.r_list, 1)
        lbtns = QHBoxLayout()
        run_btn = QPushButton("RUN")
        run_btn.setObjectName("Primary")
        run_btn.clicked.connect(self._run_selected_routine)
        del_btn = QPushButton("DELETE")
        del_btn.setObjectName("Danger")
        del_btn.clicked.connect(self._delete_selected_routine)
        lbtns.addWidget(run_btn)
        lbtns.addWidget(del_btn)
        left.addLayout(lbtns)
        lay.addLayout(left, 1)

        right = QVBoxLayout()
        right.addWidget(QLabel("Routine Name:"))
        self.r_name = QLineEdit()
        self.r_name.setPlaceholderText("e.g. game mode")
        right.addWidget(self.r_name)
        right.addWidget(QLabel("Steps (one command per line):"))
        self.r_steps = QPlainTextEdit()
        self.r_steps.setPlaceholderText("open discord\nopen riot client\nopen steam")
        right.addWidget(self.r_steps, 1)
        save_btn = QPushButton("SAVE ROUTINE")
        save_btn.setObjectName("Primary")
        save_btn.clicked.connect(self._save_routine)
        right.addWidget(save_btn)
        lay.addLayout(right, 2)

        self._refresh_routines()
        return w

    def _refresh_routines(self) -> None:
        self.r_list.clear()
        for name in sorted(self.routines.names()):
            self.r_list.addItem(name.title())

    def _on_routine_selected(self, text: str) -> None:
        key = text.strip().lower()
        steps = self.routines._routines.get(key)
        if steps is not None:
            self.r_name.setText(key)
            self.r_steps.setPlainText("\n".join(steps))

    def _save_routine(self) -> None:
        name = self.r_name.text().strip()
        steps = [ln.strip() for ln in self.r_steps.toPlainText().splitlines() if ln.strip()]
        if not name or not steps:
            QMessageBox.information(self, "Routine", "Enter a name and at least one step.")
            return
        self.routines.create_routine(name, steps)
        self._refresh_routines()

    def _run_selected_routine(self) -> None:
        item = self.r_list.currentItem()
        if item:
            self.on_run_command(item.text())
            self.accept()

    def _delete_selected_routine(self) -> None:
        item = self.r_list.currentItem()
        if item:
            self.routines.delete_routine(item.text())
            self._refresh_routines()

    # ---------- Automations ----------

    def _build_automations_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        self.a_list = QListWidget()
        lay.addWidget(self.a_list, 1)

        row = QHBoxLayout()
        self.a_cmd = QLineEdit()
        self.a_cmd.setPlaceholderText("Command (e.g. work mode)")
        self.a_when = QLineEdit()
        self.a_when.setPlaceholderText("When (e.g. every day at 9 am)")
        add_btn = QPushButton("ADD")
        add_btn.setObjectName("Primary")
        add_btn.clicked.connect(self._add_automation)
        del_btn = QPushButton("DELETE")
        del_btn.setObjectName("Danger")
        del_btn.clicked.connect(self._del_automation)
        row.addWidget(self.a_cmd, 2)
        row.addWidget(self.a_when, 2)
        row.addWidget(add_btn)
        row.addWidget(del_btn)
        lay.addLayout(row)

        self._refresh_automations()
        return w

    def _refresh_automations(self) -> None:
        self.a_list.clear()
        for t in self.automations._tasks:
            kind = "daily" if t.get("daily") else "once"
            self.a_list.addItem(f"[{t['id']}] {t['name']} — {kind} {int(t['hour']):02d}:{int(t['minute']):02d} -> {t['command']}")

    def _add_automation(self) -> None:
        msg = self.automations.schedule(self.a_cmd.text(), self.a_when.text())
        if msg.startswith("Give me") or msg.startswith("Tell me"):
            QMessageBox.information(self, "Automation", msg)
            return
        self.a_cmd.clear()
        self.a_when.clear()
        self._refresh_automations()

    def _del_automation(self) -> None:
        item = self.a_list.currentItem()
        if item and "]" in item.text():
            aid = item.text().split("]", 1)[0].lstrip("[")
            self.automations.delete_automation(aid)
            self._refresh_automations()

    # ---------- Notes & Memories ----------

    def _build_notes_memory_tab(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)

        # Notes column
        ncol = QVBoxLayout()
        ncol.addWidget(QLabel("NOTES"))
        self.n_list = QListWidget()
        ncol.addWidget(self.n_list, 1)
        nrow = QHBoxLayout()
        self.n_edit = QLineEdit()
        self.n_edit.setPlaceholderText("New note...")
        nadd = QPushButton("ADD")
        nadd.clicked.connect(self._add_note)
        ndel = QPushButton("DEL")
        ndel.setObjectName("Danger")
        ndel.clicked.connect(self._del_note)
        nrow.addWidget(self.n_edit, 1)
        nrow.addWidget(nadd)
        nrow.addWidget(ndel)
        ncol.addLayout(nrow)
        lay.addLayout(ncol, 1)

        # Memories column
        mcol = QVBoxLayout()
        mcol.addWidget(QLabel("LONG-TERM MEMORY"))
        self.m_list = QListWidget()
        mcol.addWidget(self.m_list, 1)
        mrow = QHBoxLayout()
        self.m_edit = QLineEdit()
        self.m_edit.setPlaceholderText("Fact to remember...")
        madd = QPushButton("ADD")
        madd.clicked.connect(self._add_memory)
        mdel = QPushButton("DEL")
        mdel.setObjectName("Danger")
        mdel.clicked.connect(self._del_memory)
        mrow.addWidget(self.m_edit, 1)
        mrow.addWidget(madd)
        mrow.addWidget(mdel)
        mcol.addLayout(mrow)
        lay.addLayout(mcol, 1)

        self._refresh_notes_mem()
        return w

    def _refresh_notes_mem(self) -> None:
        self.n_list.clear()
        for n in self.productivity._notes:
            self.n_list.addItem(f"[{n['id']}] {n['text']}")
        self.m_list.clear()
        for m in self.memories._items:
            self.m_list.addItem(f"[{m['id']}] {m['fact']}")

    def _add_note(self) -> None:
        if self.n_edit.text().strip():
            self.productivity.save_note(self.n_edit.text().strip())
            self.n_edit.clear()
            self._refresh_notes_mem()

    def _del_note(self) -> None:
        item = self.n_list.currentItem()
        if item and "]" in item.text():
            nid = item.text().split("]", 1)[0].lstrip("[")
            self.productivity.delete_note(nid)
            self._refresh_notes_mem()

    def _add_memory(self) -> None:
        if self.m_edit.text().strip():
            self.memories.remember(self.m_edit.text().strip())
            self.m_edit.clear()
            self._refresh_notes_mem()

    def _del_memory(self) -> None:
        item = self.m_list.currentItem()
        if item and "]" in item.text():
            mid = item.text().split("]", 1)[0].lstrip("[")
            self.memories.forget(mid)
            self._refresh_notes_mem()

    # ---------- Deep-Link Shortcuts ----------

    def _build_shortcuts_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(QLabel("Save exact discord:// links, URLs, or paths for instant <0.5s launch inside routines."))
        self.s_list = QListWidget()
        lay.addWidget(self.s_list, 1)

        row = QHBoxLayout()
        self.s_name = QLineEdit()
        self.s_name.setPlaceholderText("Name (e.g. general)")
        self.s_target = QLineEdit()
        self.s_target.setPlaceholderText("discord://-/channels/SERVER_ID/CHANNEL_ID or URL")
        add_btn = QPushButton("SAVE")
        add_btn.setObjectName("Primary")
        add_btn.clicked.connect(self._add_shortcut)
        test_btn = QPushButton("OPEN")
        test_btn.clicked.connect(self._open_shortcut)
        del_btn = QPushButton("DELETE")
        del_btn.setObjectName("Danger")
        del_btn.clicked.connect(self._del_shortcut)
        row.addWidget(self.s_name, 1)
        row.addWidget(self.s_target, 2)
        row.addWidget(add_btn)
        row.addWidget(test_btn)
        row.addWidget(del_btn)
        lay.addLayout(row)

        self._refresh_shortcuts()
        return w

    def _refresh_shortcuts(self) -> None:
        self.s_list.clear()
        for k, v in sorted(self.shortcuts.items().items()):
            self.s_list.addItem(f"{k} -> {v}")

    def _add_shortcut(self) -> None:
        if self.s_name.text().strip() and self.s_target.text().strip():
            self.shortcuts.save(self.s_name.text(), self.s_target.text())
            self.s_name.clear()
            self.s_target.clear()
            self._refresh_shortcuts()

    def _open_shortcut(self) -> None:
        item = self.s_list.currentItem()
        if item and " -> " in item.text():
            name = item.text().split(" -> ", 1)[0]
            self.shortcuts.open_shortcut(name)

    def _del_shortcut(self) -> None:
        item = self.s_list.currentItem()
        if item and " -> " in item.text():
            name = item.text().split(" -> ", 1)[0]
            self.shortcuts.delete(name)
            self._refresh_shortcuts()

    # ---------- Timers, Focus & Stopwatch ----------

    def _build_timers_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        self.t_list = QListWidget()
        lay.addWidget(self.t_list, 1)

        row1 = QHBoxLayout()
        pomo_start = QPushButton("START FOCUS (25/5)")
        pomo_start.setObjectName("Primary")
        pomo_start.clicked.connect(lambda: (self.productivity.start_pomodoro(25, 5, "Focus", True), self._refresh_timers_tab()))
        pomo_stop = QPushButton("STOP FOCUS")
        pomo_stop.setObjectName("Danger")
        pomo_stop.clicked.connect(lambda: (self.productivity.stop_pomodoro(), self._refresh_timers_tab()))
        sw_start = QPushButton("START STOPWATCH")
        sw_start.clicked.connect(lambda: (self.productivity.start_stopwatch("Stopwatch", True), self._refresh_timers_tab()))
        sw_stop = QPushButton("STOP STOPWATCH")
        sw_stop.clicked.connect(lambda: (self.productivity.stop_stopwatch(), self._refresh_timers_tab()))
        for b in (pomo_start, pomo_stop, sw_start, sw_stop):
            row1.addWidget(b)
        lay.addLayout(row1)

        row2 = QHBoxLayout()
        self.t_dur = QLineEdit()
        self.t_dur.setPlaceholderText("Duration (e.g. 5 minutes)")
        self.t_lbl = QLineEdit()
        self.t_lbl.setPlaceholderText("Label (optional)")
        add_btn = QPushButton("ADD + OVERLAY")
        add_btn.setObjectName("Primary")
        add_btn.clicked.connect(self._add_timer_from_hub)
        clr_btn = QPushButton("CANCEL ALL")
        clr_btn.setObjectName("Danger")
        clr_btn.clicked.connect(lambda: (self.productivity.cancel_timer("all"), self._refresh_timers_tab()))
        row2.addWidget(self.t_dur, 1)
        row2.addWidget(self.t_lbl, 1)
        row2.addWidget(add_btn)
        row2.addWidget(clr_btn)
        lay.addLayout(row2)
        self._refresh_timers_tab()
        return w

    def _refresh_timers_tab(self) -> None:
        self.t_list.clear()
        pomo = self.productivity.get_pomodoro_state()
        if pomo:
            self.t_list.addItem(f"[FOCUS] {pomo.get('phase', 'focus').upper()} — cycles done: {pomo.get('cycles_done', 0)}")
        sw = self.productivity.get_stopwatch_state()
        if sw:
            self.t_list.addItem(f"[STOPWATCH] {sw.get('label', 'Stopwatch')} — {int(sw.get('elapsed', 0))}s ({'running' if sw.get('running') else 'paused'})")
        for t in self.productivity.active_timers():
            ov = "overlay" if t.get("show_overlay") else "bg"
            self.t_list.addItem(f"[TIMER] {t['label']} — {int(t['remaining'])}s left ({ov}, id {t['id']})")
        if self.t_list.count() == 0:
            self.t_list.addItem("No active timers, focus sessions, or stopwatch.")

    def _add_timer_from_hub(self) -> None:
        dur = self.t_dur.text().strip()
        if not dur:
            return
        lbl = self.t_lbl.text().strip() or "Timer"
        self.productivity.set_timer(dur, lbl, show_overlay=True)
        self.t_dur.clear()
        self.t_lbl.clear()
        self._refresh_timers_tab()

    # ---------- App Auto-Triggers ----------

    def _build_triggers_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        self.tr_list = QListWidget()
        lay.addWidget(self.tr_list, 1)
        row = QHBoxLayout()
        self.tr_proc = QLineEdit()
        self.tr_proc.setPlaceholderText("Process (e.g. valorant)")
        self.tr_open = QLineEdit()
        self.tr_open.setPlaceholderText("On open command")
        self.tr_close = QLineEdit()
        self.tr_close.setPlaceholderText("On close command (optional)")
        add_btn = QPushButton("SAVE")
        add_btn.setObjectName("Primary")
        add_btn.clicked.connect(self._save_trigger_hub)
        del_btn = QPushButton("DELETE")
        del_btn.setObjectName("Danger")
        del_btn.clicked.connect(self._del_trigger_hub)
        row.addWidget(self.tr_proc, 1)
        row.addWidget(self.tr_open, 1)
        row.addWidget(self.tr_close, 1)
        row.addWidget(add_btn)
        row.addWidget(del_btn)
        lay.addLayout(row)
        self._refresh_triggers_tab()
        return w

    def _refresh_triggers_tab(self) -> None:
        self.tr_list.clear()
        if not self.app_triggers:
            self.tr_list.addItem("Triggers unavailable.")
            return
        for r in self.app_triggers.rules_snapshot():
            self.tr_list.addItem(f"{r['name']} ({r['process_name']}) | open: {r.get('on_launch_cmd', '')} | close: {r.get('on_close_cmd', '')}")

    def _save_trigger_hub(self) -> None:
        if self.app_triggers and self.tr_proc.text().strip():
            self.app_triggers.add_trigger(
                self.tr_proc.text().strip(),
                self.tr_open.text().strip(),
                self.tr_close.text().strip(),
            )
            self.tr_proc.clear()
            self.tr_open.clear()
            self.tr_close.clear()
            self._refresh_triggers_tab()

    def _del_trigger_hub(self) -> None:
        item = self.tr_list.currentItem()
        if self.app_triggers and item and " (" in item.text():
            name = item.text().split(" (", 1)[0].strip()
            self.app_triggers.remove_trigger(name)
            self._refresh_triggers_tab()

    # ---------- Clipboard History & Undo ----------

    def _build_clipboard_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        self.cb_list = QListWidget()
        lay.addWidget(self.cb_list, 1)
        row = QHBoxLayout()
        restore_btn = QPushButton("RESTORE SELECTED")
        restore_btn.setObjectName("Primary")
        restore_btn.clicked.connect(self._restore_clip_hub)
        sum_btn = QPushButton("SUMMARIZE LATEST")
        sum_btn.clicked.connect(lambda: self.on_run_command("summarize clipboard"))
        undo_btn = QPushButton("UNDO LAST ACTION")
        undo_btn.clicked.connect(lambda: self.on_run_command("undo that"))
        clr_btn = QPushButton("CLEAR")
        clr_btn.setObjectName("Danger")
        clr_btn.clicked.connect(lambda: (self.clipboard_history.clear() if self.clipboard_history else None, self._refresh_clipboard_tab()))
        for b in (restore_btn, sum_btn, undo_btn, clr_btn):
            row.addWidget(b)
        lay.addLayout(row)
        self._refresh_clipboard_tab()
        return w

    def _refresh_clipboard_tab(self) -> None:
        self.cb_list.clear()
        if not self.clipboard_history:
            return
        for idx, row in enumerate(self.clipboard_history.items(25), 1):
            snip = " ".join(row.get("text", "").split())[:90]
            self.cb_list.addItem(f"#{idx} [{row.get('time', '')}] {snip}")

    def _restore_clip_hub(self) -> None:
        row_idx = self.cb_list.currentRow()
        if self.clipboard_history and row_idx >= 0:
            self.clipboard_history.restore_item(row_idx + 1, paste_now=False)

    # ---------- System Companions & Plugins ----------

    def _build_system_plugins_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        self.sys_info = QPlainTextEdit()
        self.sys_info.setReadOnly(True)
        lay.addWidget(self.sys_info, 1)

        row1 = QHBoxLayout()
        b_vl_en = QPushButton("ENROLL VOICE LOCK")
        b_vl_en.clicked.connect(lambda: self.on_run_command("enroll my voice"))
        b_vl_cl = QPushButton("CLEAR VOICEPRINT")
        b_vl_cl.setObjectName("Danger")
        b_vl_cl.clicked.connect(lambda: (self.speaker_lock.clear() if self.speaker_lock else None, self._refresh_sys_tab()))
        b_pr_on = QPushButton("START PHONE REMOTE")
        b_pr_on.setObjectName("Primary")
        b_pr_on.clicked.connect(lambda: (self.phone_remote.start() if self.phone_remote else None, self._refresh_sys_tab()))
        b_pr_off = QPushButton("STOP PHONE REMOTE")
        b_pr_off.clicked.connect(lambda: (self.phone_remote.stop() if self.phone_remote else None, self._refresh_sys_tab()))
        for b in (b_vl_en, b_vl_cl, b_pr_on, b_pr_off):
            row1.addWidget(b)
        lay.addLayout(row1)

        row2 = QHBoxLayout()
        b_dl = QPushButton("ORGANIZE DOWNLOADS")
        b_dl.clicked.connect(lambda: self.on_run_command("organize downloads"))
        b_pl = QPushButton("RELOAD PLUGINS")
        b_pl.clicked.connect(lambda: (self.on_run_command("reload plugins"), self._refresh_sys_tab()))
        b_upd = QPushButton("CHECK UPDATES")
        b_upd.clicked.connect(lambda: self.on_run_command("check for updates"))
        b_inst = QPushButton("INSTALL UPDATE")
        b_inst.clicked.connect(lambda: self.on_run_command("install update"))
        b_diag = QPushButton("DIAGNOSTICS")
        b_diag.clicked.connect(lambda: self.on_run_command("run diagnostics"))
        b_ref = QPushButton("REFRESH")
        b_ref.clicked.connect(self._refresh_sys_tab)
        for b in (b_dl, b_pl, b_upd, b_inst, b_diag, b_ref):
            row2.addWidget(b)
        lay.addLayout(row2)
        self._refresh_sys_tab()
        return w

    def _refresh_sys_tab(self) -> None:
        lines = []
        if self.speaker_lock:
            lines.append("Voice Lock: " + self.speaker_lock.status())
        if self.phone_remote:
            lines.append("Phone Remote: " + self.phone_remote.status())
        if self.screen_time:
            lines.append("Screen Time: " + self.screen_time.summary(1))
        if self.plugin_manager:
            lines.append("Plugins: " + self.plugin_manager.summary())
        self.sys_info.setPlainText("\n\n".join(lines) or "All systems operational.")
