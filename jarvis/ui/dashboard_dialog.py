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
    ) -> None:
        super().__init__(parent)
        self.routines = routines
        self.automations = automations
        self.productivity = productivity
        self.memories = memories
        self.shortcuts = shortcuts
        self.on_run_command = on_run_command

        self.setWindowTitle("N.O.V.A. — Command Center")
        self.resize(680, 500)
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
        tabs.addTab(self._build_notes_memory_tab(), "NOTES && MEMORY")
        tabs.addTab(self._build_shortcuts_tab(), "SHORTCUTS")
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
