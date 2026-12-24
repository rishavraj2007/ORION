"""ORION's window: the circle in the middle, everything else centred around it."""
import sys
import time
from datetime import datetime
from threading import Event, Thread

from PySide6.QtCore import QBuffer, QEvent, QObject, Qt, QThread, QTimer, Signal, Slot
from PySide6.QtGui import QCursor, QGuiApplication, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QButtonGroup, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox,
                               QPushButton, QSizePolicy, QStackedWidget, QSystemTrayIcon,
                               QTextBrowser, QVBoxLayout, QWidget)

from core import automation
from core.brain import MODES, BuddyBrain
from core.desktop_job import DesktopJob, matches as desktop_request, automatic
from core.commands import Commands, tidy, OFFLINE
from core.speaker import Speech, engine
from core.store import (Chats, Settings, memory_from, start_with_windows,
                        starts_with_windows)
from core.tools import Tools
from core.voice import VoiceThread
from core import shortcuts
from core import mail_reader
from ui.tasks import Tasks
from ui.google_panel import GooglePanel
import re
from ui.organizer import OrganizerWindow
from ui.mini import MiniWindow
from ui.orb import Orb

SCREENSHOT_WORDS = {"take screenshot", "take a screenshot", "screenshot", "capture screen",
                    "capture my screen"}
SLEEP_WORDS = {"sleep", "go to sleep", "go to standby", "standby", "stop listening"}

STYLE = """
QMainWindow, QWidget#page { background: #050E19; }
QWidget { color: #E0F5FF; font-family: 'Segoe UI', 'Nirmala UI'; font-size: 15px; }
QLabel#name { font-family: 'Segoe UI Light', 'Segoe UI', sans-serif; font-size: 25px; color: #64E7FF; }
QLabel#status { font-family: 'Segoe UI Light', 'Segoe UI', sans-serif; font-size: 29px; color: #D3F6FF; }
QLabel#source { color: #8CB7CB; font-size: 13px; }
QLabel#you { color: #A4CADD; font-size: 15px; }
QTextBrowser { background: transparent; border: none; font-size: 17px;
               selection-background-color: #64E7FF; selection-color: #031524; }
QLineEdit { background: #0B1C2C; border: 1px solid #25445D; border-radius: 25px;
            padding: 0 22px; min-height: 48px; selection-background-color: #64E7FF;
            selection-color: #031524; }
QLineEdit:focus { border: 1px solid #42CCEB; }
QPushButton { background: transparent; border: 1px solid transparent; border-radius: 17px;
              padding: 0 16px; min-height: 34px; color: #AACBDD; }
QPushButton:hover { background: #102B40; color: #E0F5FF; }
QPushButton:focus { border: 1px solid #E0F5FF; }
QPushButton:checked { background: #103346; border-color: #216883; color: #78EAFF; }
QPushButton#send { background: #52DBFA; color: #031524; border-radius: 24px;
                   min-height: 48px; padding: 0 26px; font-weight: 600; }
QPushButton#send:hover { background: #92EDFF; }
QPushButton#send:disabled { background: #133044; color: #82A5BB; }
QWidget#confirm { background: #0B1E30; border: 1px solid #216883; border-radius: 18px; }
QWidget#confirm QLabel { background: transparent; }
QLabel#question { font-size: 17px; font-weight: 600; color: #D3F6FF; }
QLabel#detail { color: #AACBDD; }
QPushButton#no { border: 1px solid #315976; color: #E0F5FF; }
QPushButton#yes { background: #52DBFA; color: #031524; font-weight: 600; }
QListWidget { background: transparent; border: none; outline: none; }
QListWidget::item { padding: 10px 12px; border-radius: 10px; color: #AACBDD; }
QListWidget::item:hover { background: #0B1C2C; }
QListWidget::item:selected { background: #103346; color: #78EAFF; }
QMenu { background: #0B1E30; border: 1px solid #315976; padding: 6px; }
QMenu::item { padding: 8px 26px; border-radius: 6px; }
QMenu::item:selected { background: #133247; color: #78EAFF; }
QMenu::separator { height: 1px; background: #25445D; margin: 6px 8px; }
QMessageBox { background: #0B1E30; }
QScrollBar:vertical { background: transparent; width: 8px; }
QScrollBar::handle:vertical { background: #285775; border-radius: 4px; min-height: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
"""


class Desk(QObject):
    """Lets the worker safely ask the window to do something, and wait for the result."""
    call = Signal(object)

    def __init__(self):
        super().__init__()
        self.closing = Event()
        self.call.connect(self.run_job)

    @Slot(object)
    def run_job(self, job):       # always runs in the window's own thread
        job()

    def do(self, action, wait=10):
        box, ready = [], Event()

        def job():
            try:
                action(lambda value=None: (box.append(value), ready.set()))
            except Exception as error:
                print("ORION window error:", error)
                ready.set()
        self.call.emit(job)
        for _ in range(int(wait * 10)):
            if ready.wait(0.1) or self.closing.is_set():
                break
        return box[0] if box else None


class Worker(QObject):
    """Runs commands and AI questions away from the window, so it never freezes."""
    request = Signal(int, str, str, object)
    load = Signal(object)            # start again from these earlier messages
    step = Signal(str)
    piece = Signal(int, str)         # part of an answer, as it arrives
    done = Signal(int, str, str, str)     # (question number, text to show, text to say)

    def __init__(self, tools):
        super().__init__()
        self.tools = tools
        self.previous = ""
        self.brain, self.commands = BuddyBrain(tools, self.step.emit), Commands(tools)
        self.request.connect(self.work)
        self.load.connect(self.load_chat)

    @Slot(int, str, str, object)
    def work(self, number, text, mode, cancel=None):
        try:
            intent=mail_reader.request(text)
            if intent:
                self.previous=""
                self.step.emit("Reading Gmail directly")
                shown,spoken=mail_reader.answer(intent)
                self.done.emit(number,shown,spoken,"gmail")
                return
            sequence=shortcuts.plan(text)
            if sequence:
                if isinstance(sequence,list) and sequence[0][0]=="music":
                    self.step.emit("Finding the song and checking browser playback")
                result=shortcuts.perform(sequence,text,self.commands,self.tools)
                self.done.emit(number,result,"Your saved memories are on screen." if tidy(text) in {"show my memories","what do you remember about me"} else result,"routine")
                return
            direct=automation.ASK.fullmatch(text.strip())
            cmd=tidy(text)
            if direct or cmd in automation.DAILY or cmd in automation.STATUS:
                if direct:
                    self.step.emit("Asking Nemotron locally")
                    result,source=automation.ask_local(direct[1])
                elif cmd in automation.DAILY:
                    self.step.emit("Checking calendar and planning focus time")
                    result,source=automation.today(),"planner"
                else:
                    result,source=automation.background_status(),"background"
                self.previous=result
                self.done.emit(number,result,result.split("\n")[0],source)
                return
            if desktop_request(text):
                job = DesktopJob(self.tools, self.brain.local, self.step.emit, cancel or Event())
                job.auto_screen=getattr(self,"auto_screen",False)
                result = job.run(text)
                self.previous = result
                self.done.emit(number, result, result.split("\n")[0], "desktop")
                return
            offline = OFFLINE.fullmatch(text.strip())
            if offline:
                result, source = self.brain.offline(offline[1],lambda piece:self.piece.emit(number,piece))
                self.previous = result if source=="offline" else ""
                self.done.emit(number,result,"",source)
                return
            if tidy(text) in SCREENSHOT_WORDS:
                result = self.tools.run("take_screenshot", "")
            else:
                result = self.commands.run(text,self.previous)
            if result is not None:
                self.previous = result
                self.done.emit(number, result, result.split("\n")[0], "command")
                return
            answer, source = self.brain.ask(text, mode, lambda p: self.piece.emit(number, p))
            self.previous = answer if source!="error" else ""
            self.done.emit(number, answer, "", source)
        except Exception as error:
            print("ORION error:", error)
            self.done.emit(number, f"Sorry Sir, that didn't work: {error}", "Sorry Sir, that didn't work.", "command")

    @Slot(object)
    def load_chat(self, history):
        self.previous = history[-1]["content"] if history and history[-1]["role"]=="assistant" else ""
        self.brain.reset(history)


class BuddyWindow(QMainWindow):
    mail_finished=Signal(object)
    def __init__(self):
        super().__init__()
        self.setWindowTitle("ORION")
        self.resize(900, 800)
        self.setMinimumSize(560, 620)
        self.setStyleSheet(STYLE)
        self.voice = self.speech = None
        self.voice_state = "off"
        self.desktop_cancel = None
        self.busy = False
        self.fresh = True           # nothing asked since opening or New chat
        self.doing = "Thinking"
        self.number = 0             # ignores late answers from a cleared chat
        self.log = []
        self.settings, self.chats = Settings(), Chats()
        self.mini = MiniWindow(self.settings)
        self.mini.orb.clicked.connect(self.orb_clicked)
        self.mini.orb.opened.connect(self.show_full)
        self.mini.orb.menu.connect(lambda spot: self.make_menu().exec(spot))
        self.muted, self.partial = False, ""
        self.draw_timer = QTimer(self, interval=90, singleShot=True,
                                 timeout=lambda: self.show_reply(self.partial))
        self.speeches = set()       # keeps each one alive until it has finished
        self.build()

        self.thread_ = QThread(self)
        self.desk = Desk()
        self.tools = Tools(self.ask_yes_no, self.capture, self.clipboard)
        self.worker = Worker(self.tools)
        self.worker.auto_screen=self.settings.get("auto_screen",False)
        self.worker.step.connect(self.show_step)
        self.worker.moveToThread(self.thread_)
        self.worker.piece.connect(self.worker_piece)
        self.worker.done.connect(self.worker_done)
        self.thread_.start()
        QShortcut(QKeySequence(Qt.Key_Escape), self, activated=self.stop_speaking)
        self.refresh()
        self.entry.setFocus()
        self.mail_done=""
        self.mail_ready=None
        self.mail_running=False
        self.mail_retry=0
        self.mail_finished.connect(self.accept_digest)
        self.reminder_timer = QTimer(self, interval=5000, timeout=self.check_reminders)
        self.reminder_timer.start()
        Thread(target=self.warm_up, daemon=True).start()
        self.worker.brain.local.wake_soon()
        self.clock = QTimer(self, interval=1000, timeout=self.update_panel)
        self.clock.start()
        self.update_panel()

    def update_panel(self):
        local = self.worker.brain.local.status.upper()
        self.telemetry.setText(f"{datetime.now():%a  %d %b   %H:%M:%S}     /     "
                               f"LOCAL AI  {local}     /     MIC  {self.voice_state.upper()}")

    # ---------- Layout ----------
    def build(self):
        page = QWidget(objectName="page")
        self.setCentralWidget(page)
        outer = QVBoxLayout(page)
        outer.setContentsMargins(30, 20, 30, 28)
        outer.setSpacing(12)

        top = QHBoxLayout()
        top.addWidget(QLabel("ORION", objectName="name"), 1)
        self.history_button = QPushButton("History", checkable=True)
        self.history_button.toggled.connect(self.show_history)
        self.voice_button = QPushButton("Voice", checkable=True)
        self.voice_button.setToolTip("Keep the microphone on and wait for the word ORION")
        self.voice_button.clicked.connect(self.toggle_voice)
        small = QPushButton("Small")
        small.setToolTip("Shrink to a floating circle")
        small.clicked.connect(self.show_small)
        more = QPushButton("Options")
        more.clicked.connect(lambda: self.make_menu().exec(
            more.mapToGlobal(more.rect().bottomLeft())))
        new = QPushButton("New chat")
        new.clicked.connect(self.new_chat)
        for button in (self.voice_button, self.history_button, new, small, more):
            top.addWidget(button)
        outer.addLayout(top)

        home = QWidget()
        middle = QVBoxLayout(home)
        middle.setContentsMargins(0, 0, 0, 0)
        middle.setSpacing(6)
        self.orb = Orb()
        self.orb.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.orb.clicked.connect(self.orb_clicked)
        self.status = QLabel(objectName="status", alignment=Qt.AlignCenter)
        self.you = QLabel(objectName="you", alignment=Qt.AlignCenter, wordWrap=True)
        self.you.setTextFormat(Qt.PlainText)
        self.reply = QTextBrowser(openExternalLinks=True)
        self.reply.setMaximumWidth(680)
        self.reply.setFixedHeight(0)
        self.build_confirm()
        self.telemetry = QLabel(alignment=Qt.AlignCenter)
        self.telemetry.setStyleSheet("font: 13px Consolas; color:#89C8DD;")
        middle.addWidget(self.telemetry)
        middle.addWidget(self.orb, 1)
        middle.addWidget(self.status)
        middle.addWidget(self.you)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.reply, 20)
        row.addStretch(1)
        middle.addLayout(row)
        self.source = QLabel(objectName="source", alignment=Qt.AlignCenter)
        middle.addWidget(self.source)
        middle.addWidget(self.confirm_box, 0, Qt.AlignHCenter)
        shortcuts = QHBoxLayout()
        shortcuts.addStretch()
        self.brief = QPushButton("Brief me")
        self.brief.clicked.connect(lambda: self.ask("Brief me") if not self.busy else None)
        shortcuts.addWidget(self.brief)
        shortcuts.addWidget(QPushButton("Google", clicked=lambda: self.google_panel.route("Google")))
        self.stop_job = QPushButton("Stop task", clicked=self.stop_desktop)
        self.stop_job.setStyleSheet("color:#FFBB99;border:1px solid #AE5936;")
        shortcuts.addWidget(self.stop_job)
        QShortcut(QKeySequence("Ctrl+Shift+."), self, activated=self.stop_desktop)
        shortcuts.addWidget(QPushButton("Organizer", clicked=self.show_organizer))
        shortcuts.addWidget(QPushButton("Automatic tasks", clicked=self.show_tasks))
        shortcuts.addStretch()
        middle.addLayout(shortcuts)

        past = QWidget()
        sides = QHBoxLayout(past)
        sides.setContentsMargins(0, 8, 0, 0)
        sides.setSpacing(18)
        self.chat_list = QListWidget()
        self.chat_list.setFixedWidth(230)
        self.chat_list.setWordWrap(False)
        self.chat_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.chat_list.currentItemChanged.connect(self.show_chat)
        self.history = QTextBrowser(openExternalLinks=True)
        right = QVBoxLayout()
        right.addWidget(self.history, 1)
        actions = QHBoxLayout()
        self.carry_on = QPushButton("Continue this chat", objectName="yes")
        self.carry_on.clicked.connect(self.continue_chat)
        self.remove = QPushButton("Delete", objectName="no")
        self.remove.clicked.connect(self.delete_chat)
        actions.addWidget(self.carry_on)
        actions.addWidget(self.remove)
        actions.addStretch()
        right.addLayout(actions)
        sides.addWidget(self.chat_list)
        sides.addLayout(right, 1)
        self.pages = QStackedWidget()
        self.pages.addWidget(home)
        self.pages.addWidget(past)
        outer.addWidget(self.pages, 1)

        modes = QHBoxLayout()
        modes.setSpacing(8)
        modes.addStretch()
        self.mode_group = QButtonGroup(self)
        for mode in MODES:
            button = QPushButton(mode, checkable=True, checked=mode == "Chat")
            self.mode_group.addButton(button)
            modes.addWidget(button)
        modes.addStretch()
        outer.addLayout(modes)

        bottom = QHBoxLayout()
        bottom.setSpacing(10)
        bottom.addStretch(1)
        self.entry = QLineEdit(placeholderText="Ask me anything, or tell me what to do")
        self.entry.setMaximumWidth(600)
        self.entry.returnPressed.connect(self.send_typed)
        self.send = QPushButton("Send", objectName="send")
        self.send.clicked.connect(self.send_typed)
        bottom.addWidget(self.entry, 20)
        bottom.addWidget(self.send)
        bottom.addStretch(1)
        outer.addLayout(bottom)

    def build_confirm(self):
        self.confirm_box = QWidget(objectName="confirm")
        self.confirm_box.setAttribute(Qt.WA_StyledBackground)
        self.confirm_box.setMinimumWidth(420)
        box = QVBoxLayout(self.confirm_box)
        box.setContentsMargins(22, 16, 22, 16)
        self.question = QLabel(objectName="question", alignment=Qt.AlignCenter, wordWrap=True)
        self.detail = QLabel(objectName="detail", alignment=Qt.AlignCenter, wordWrap=True)
        self.detail.setTextFormat(Qt.PlainText)
        self.question.setTextFormat(Qt.PlainText)
        self.status.setTextFormat(Qt.PlainText)
        for label in (self.question, self.detail):
            label.setTextFormat(Qt.PlainText)
            box.addWidget(label)
        row = QHBoxLayout()
        self.no = QPushButton("No", objectName="no")
        self.yes = QPushButton("Yes", objectName="yes")
        for button in (self.no, self.yes):
            row.addWidget(button)
        self.no.clicked.connect(lambda: self.confirmed(False))
        self.yes.clicked.connect(lambda: self.confirmed(True))
        box.addLayout(row)
        self.confirm_box.hide()
        self.on_confirm = None

    # ---------- What the circle and status show ----------
    @staticmethod
    def greeting():
        hour = datetime.now().hour
        return ("Good morning, Sir" if 4 <= hour < 12 else
                "Good afternoon, Sir" if hour < 17 and hour >= 12 else "Good evening, Sir")

    def show_step(self, text):
        if self.busy:
            self.doing = text
            self.refresh()

    def refresh(self):
        if self.speech and (self.speech.audible or not self.busy):
            state, text = "speaking", "Speaking. Tap to interrupt"
        elif self.busy:
            state, text = "thinking", self.doing
        else:
            state, text = {
                "off": ("off", self.greeting()),
                "loading": ("thinking", "Getting ready to listen..."),
                "standby": ("standby", "Say \"ORION\" or tap the circle"),
                "listening": ("listening", "I'm listening, Sir"),
                "transcribing": ("thinking", "Got it..."),
            }[self.voice_state]
        if self.on_confirm:
            state, text = "standby", "Shall I, Sir?"
        self.orb.set_state(state)
        self.mini.orb.set_state(state)
        self.status.setText(text)
        if self.fresh:
            self.you.setText("" if state != "off" else "Continuing our last chat" if self.log
                             else "Tap the circle to talk, or type below")
        self.brief.setEnabled(not self.busy)
        self.stop_job.setVisible(self.busy and self.desktop_cancel is not None)
        self.send.setEnabled(not self.busy)
        self.voice_button.setChecked(self.voice is not None)

    def show_reply(self, text):
        self.reply.setMarkdown(text)
        cursor = self.reply.textCursor()
        cursor.select(cursor.SelectionType.Document)
        if "\n" not in text.strip():        # short answers look best centred
            block = cursor.blockFormat()
            block.setAlignment(Qt.AlignCenter)
            cursor.mergeBlockFormat(block)
        QTimer.singleShot(0, self.fit_reply)

    def fit_reply(self):
        if not self.reply.toPlainText().strip():
            self.reply.setFixedHeight(0)
            return
        height = int(self.reply.document().size().height()) + 8
        self.reply.setFixedHeight(min(height, int(self.height() * 0.30)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        QTimer.singleShot(0, self.fit_reply)

    # ---------- Saved chats ----------
    def show_history(self, on):
        if on:
            self.chat_list.blockSignals(True)
            self.chat_list.clear()
            for chat in self.chats.newest_first():
                item = QListWidgetItem(chat["title"])
                item.setData(Qt.UserRole, chat["id"])
                item.setToolTip(f"{datetime.fromisoformat(chat['when']):%d %B, %I:%M %p}")
                self.chat_list.addItem(item)
                if chat["id"] == self.chats.current:
                    self.chat_list.setCurrentItem(item)
            if not self.chat_list.currentItem():
                self.chat_list.setCurrentRow(0)
            self.chat_list.blockSignals(False)
            self.show_chat()
        self.pages.setCurrentIndex(1 if on else 0)

    def picked_chat(self):
        item = self.chat_list.currentItem()
        return self.chats.find(item.data(Qt.UserRole)) if item else None

    def show_chat(self, *_):
        chat = self.picked_chat()
        self.carry_on.setVisible(bool(chat))
        self.remove.setVisible(bool(chat))
        self.history.setMarkdown("\n\n".join(
            f"**{who}** · {datetime.fromisoformat(when):%d %b, %I:%M %p}\n\n{text}\n\n---"
            for who, when, text in chat["log"]) if chat else "No saved chats yet.")
        bar = self.history.verticalScrollBar()
        QTimer.singleShot(0, lambda: bar.setValue(bar.maximum()))

    def open_chat(self, chat):
        self.chats.current = chat["id"]
        self.log, self.fresh = [list(line) for line in chat["log"]], True
        self.worker.load.emit(memory_from(self.log))

    def continue_chat(self):
        chat = self.picked_chat()
        if chat:
            self.new_chat()
            self.open_chat(chat)
            self.refresh()

    def delete_chat(self):
        chat = self.picked_chat()
        if chat and QMessageBox.question(self, "Delete chat", f"Delete \"{chat['title']}\"? "
                                         "This can't be undone.") == QMessageBox.Yes:
            if chat["id"] == self.chats.current:
                self.new_chat()
            self.chats.delete(chat["id"])
            self.history_button.setChecked(True)
            self.show_history(True)

    # ---------- Big window, small circle and menu ----------
    def begin(self, small):
        """Called once, when ORION opens."""
        self.tray = QSystemTrayIcon(QIcon(QApplication.windowIcon()), self)
        self.tray.setToolTip("ORION")
        self.tray.activated.connect(self.tray_clicked)
        self.tray.show()
        self.tasks = Tasks(self)
        self.google_panel = GooglePanel(self)
        if not self.settings.get("startup_set"):        # enable startup in Options
            pass
            self.settings.set("startup_set", True)
        last = self.chats.recent()
        if last:
            self.open_chat(last)
        self.refresh()
        self.show_small() if small else self.show_full()
        if self.settings.get("listen_on_start"):
            self.start_voice(listen=False)

    def show_small(self):
        self.history_button.setChecked(False)
        self.mini.place()
        self.mini.show()
        self.hide()

    def show_full(self):
        self.mini.hide()
        self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
        self.show()
        self.come_forward()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.WindowStateChange and self.isMinimized():
            QTimer.singleShot(0, self.minimised)

    def minimised(self):
        if self.isMinimized():
            self.setWindowState(self.windowState() & ~Qt.WindowMinimized)   # keeps full size
            self.show_small()

    def tray_clicked(self, reason):
        if reason == QSystemTrayIcon.Context:
            self.make_menu().exec(QCursor.pos())
        else:
            self.show_full()

    def show_organizer(self):
        if not hasattr(self, "organizer"):
            self.organizer = OrganizerWindow(self,self.worker.commands.book)
        self.organizer.refresh()
        self.organizer.showNormal()
        self.organizer.raise_()
        self.organizer.activateWindow()

    def show_tasks(self):
        self.tasks.showNormal()
        self.tasks.raise_()
        self.tasks.activateWindow()

    def toggle_auto_screen(self,on):
        self.settings.set("auto_screen",on)
        self.worker.auto_screen=on
        if not on:
            self.stop_desktop()

    def show_alerts(self):
        from ui.alert_panel import AlertPanel
        if not hasattr(self,"alert_panel"):
            self.alert_panel=AlertPanel(self)
        self.alert_panel.refresh()
        self.alert_panel.show()
        self.alert_panel.raise_()
        self.alert_panel.activateWindow()

    def make_menu(self):
        menu = QMenu(self.mini)
        menu.setStyleSheet(STYLE)
        if self.desktop_cancel is not None:
            menu.addAction("Stop desktop task", self.stop_desktop)
        menu.addAction("Notifications and WhatsApp...", self.show_alerts)
        menu.addAction("Gmail and Google Calendar...", lambda: self.google_panel.route("Google"))
        menu.addAction("Plan my day", lambda: self.ask("Plan my day") if not self.busy else None)
        menu.addAction("Automation status", lambda: self.ask("Automation status") if not self.busy else None)
        menu.addAction("Organizer...", self.show_organizer)
        menu.addAction("Automatic tasks...", self.show_tasks)
        if self.isVisible():
            menu.addAction("Shrink to small circle", self.show_small)
        else:
            menu.addAction("Open ORION", self.show_full)
        menu.addAction("Turn voice off" if self.voice else "Turn voice on", self.toggle_voice)
        menu.addAction("Choose microphone...",self.choose_microphone)
        languages=menu.addMenu("Speech language")
        for label,code in (("Automatic",None),("English","en"),("Hindi","hi")):
            item=languages.addAction(label)
            item.setCheckable(True)
            item.setChecked(self.settings.get("speech_language","en")==code)
            item.triggered.connect(lambda _,c=code:self.set_language(c))
        menu.addSeparator()
        for text, on, change in (
                ("Learn focus hours and suggest sessions", self.settings.get("focus_hints",True),
                 lambda on:self.settings.set("focus_hints",on)),
                ("Voice interruption (experimental, use headphones)", self.settings.get("interrupt_voice",False),
                 self.toggle_interrupt),
                ("Listen for follow-ups for 14 seconds", self.settings.get("follow_up",True),
                 lambda on:self.settings.set("follow_up",on)),
                ("Run local jobs and mail checks when closed", self.settings.get("background_enabled",True),
                 lambda on:self.settings.set("background_enabled",on)),
                ("Automatic local screen help", self.settings.get("auto_screen",False), self.toggle_auto_screen),
                ("Speak evening Gmail summary at 7 PM", self.settings.get("evening_mail",False),
                 self.toggle_evening),
                ("Daily overview after 8 AM", self.settings.get("daily_summary",True),
                 lambda on:self.settings.set("daily_summary",on)),
                ("Start with Windows", starts_with_windows(), self.set_startup),
                ("Listen for \"ORION\" when it starts", self.settings.get("listen_on_start", False),
                 lambda on: self.settings.set("listen_on_start", on))):
            choice = menu.addAction(text)
            choice.setCheckable(True)
            choice.setChecked(on)
            choice.triggered.connect(change)
        menu.addSeparator()
        menu.addAction("Close ORION", self.close)
        return menu

    @staticmethod
    def set_startup(on):
        try:
            start_with_windows(on)
        except OSError as error:
            print("ORION could not change startup:", error)

    def set_level(self, level):
        self.orb.set_level(level)
        self.mini.orb.set_level(level)

    def remember(self, who, text):
        self.log.append([who, datetime.now().isoformat(), text])
        if who == "ORION":
            self.chats.update(self.log)

    # ---------- Asking and answering ----------
    def send_typed(self):
        text = self.entry.text().strip()
        if text and not self.busy:
            self.entry.clear()
            self.ask(text)

    def stop_desktop(self):
        if self.desktop_cancel is not None:
            self.desktop_cancel.set()
            if self.on_confirm:
                self.confirmed(False)
            self.doing = "Stopping before the next action"
            self.refresh()

    def ask(self, text):
        if tidy(text) in {"show alerts","show my alerts","show notifications","open notifications","whatsapp settings"}:
            self.show_alerts()
            self.release_microphone()
            return
        queued=automation.QUEUE.fullmatch(text.strip())
        if queued and not automatic(text):
            self.stop_speaking()
            if self.voice:
                self.voice.hold.set()
            self.history_button.setChecked(False)
            self.you.setText("Local writing  /  Nemotron")
            self.fresh=False
            self.source.setText("Offline draft only  /  No external actions")
            try:
                answer=self.tasks.enqueue_local(*automation.queue_request(queued,datetime.now()))
            except ValueError as exc:
                answer=str(exc)
            except Exception:
                answer="The task queue is unavailable. Check Automatic tasks."
            self.busy=True
            self.private_plan=True
            self.answer(answer,answer)
            return
        mail_intent=mail_reader.request(text)
        google_text=re.sub(r"^(?:(?:hey|ok|okay)[, ]+)?(?:orion[, ]+)?(?:please )?","",text.strip(),flags=re.I)
        if not mail_intent and re.fullmatch(r"(?:(?:connect|open|show|check|read|show me|what is|what's)(?: my)? )?(?:google calendar|google account|gmail|inbox|unread emails?|emails?|calendar|schedule|agenda)(?: for today| today)?[.!?]*|schedule .+",google_text,re.I):
            self.stop_speaking()
            if self.voice:
                self.voice.awake.clear()
                self.voice.hold.clear()
            self.google_panel.route(google_text)
            return
        sequence=shortcuts.plan(text)
        if self.voice and isinstance(sequence,list) and sequence[0][0] in {"music","media"}:
            self.voice.awake.clear()  # avoid treating lyrics as follow-up commands
        self.focus_requested=isinstance(sequence,list) and any(k=="focus" for k,v in sequence)
        self.desktop_cancel = Event() if not mail_intent and not sequence and desktop_request(text) else None
        self.stop_speaking()
        self.muted, self.partial = False, ""
        self.source.clear()
        self.history_button.setChecked(False)
        if self.voice:
            self.voice.hold.set()
        self.you.setText(text if len(text) < 160 else text[:157] + "...")
        self.fresh = False
        self.private_plan = bool(mail_intent) or (isinstance(sequence,list) and sequence[0][0] in {"workflow","alias","music","media"}) or sequence=="personal" or tidy(text) in automation.DAILY or desktop_request(text)
        if not self.private_plan:
            self.remember("You", text)
        self.show_reply("")
        command = tidy(text)
        if self.voice and command in SLEEP_WORDS:
            self.voice.awake.clear()
            self.busy = True
            self.answer("Going to standby. Say ORION when you need me.", "Going to standby.")
        else:
            self.busy, self.doing = True, "Reading Gmail directly" if mail_intent else "Reading screen locally" if automatic(text) and self.worker.auto_screen else "Thinking"
            self.refresh()
            self.number += 1
            self.worker.request.emit(self.number, text, self.mode_group.checkedButton().text(), self.desktop_cancel)

    def worker_piece(self, number, piece):
        if number != self.number or not self.busy:
            return
        self.partial += piece
        if not self.speech and not self.muted:
            self.start_speech(Speech())
        if self.speech:
            self.speech.feed(piece)
        if not self.draw_timer.isActive():
            self.draw_timer.start()

    def worker_done(self, number, shown, spoken, source):
        if number != self.number or not self.busy:
            return
        self.desktop_cancel = None
        self.source.setText({"gmail":"Gmail  /  Read only  /  Not saved in chat","routine":"Local shortcuts","nvidia":"NVIDIA Nemotron 3 Nano 4B  /  On this PC",
                             "gemma_backup":"Nemotron unavailable  /  Local Gemma",
                             "planner":"Personal plan  /  No calendar changes",
                             "background":"Windows background checks",
                             "desktop": "On this PC  /  Desktop assistance", "free": "Answered on your laptop, free",
                             "offline": "Gemma only  /  Local answer",
                             "backup": "Answered locally while OpenAI was unavailable",
                             "error": "Request interrupted",
                             "openai": "Answered by OpenAI",
                             "loading": "Answered by OpenAI while the free brain loads"}.get(source, ""))
        if source=="routine" and getattr(self,"focus_requested",False) and self.settings.get("focus_hints",True) and "remind" in shown.lower():
            shortcuts.focus_hint(datetime.now(),True)
        if spoken:                  # a simple command, nothing was streamed
            self.answer(shown, spoken)
            return
        self.draw_timer.stop()
        self.busy = False
        self.remember("ORION", shown)
        self.show_reply(shown)
        if self.speech:
            self.speech.finish()
            self.refresh()
        else:
            self.release_microphone()

    def toggle_interrupt(self,on):
        self.settings.set("interrupt_voice",on)
        if self.voice:
            self.voice.playback=self.speech if on else None

    def interrupt_reply(self,speech):
        if (not self.voice or self.sender() is not self.voice or self.speech is not speech
                or self.on_confirm or self.desktop_cancel is not None
                or not self.settings.get("interrupt_voice",False)):
            return
        if self.busy:
            # An earlier streaming answer may finish later. Ignore its signals.
            self.number+=1
            self.busy=False
            self.draw_timer.stop()
            self.partial=""
        self.voice.awake.set()
        self.stop_speaking()

    def start_speech(self, speech):
        self.speech = speech
        if self.voice:
            self.voice.hold.set()
            self.voice.playback=speech if self.settings.get("interrupt_voice",False) else None
        speech.level.connect(self.set_level)
        speech.talking.connect(self.refresh)
        speech.finished.connect(lambda: self.speech_ended(speech))
        self.speeches.add(speech)
        speech.start()

    def answer(self, shown, spoken):
        if not self.busy:           # the chat was cleared while ORION was thinking
            return
        self.busy = False
        if getattr(self,"private_plan",False):
            self.private_plan=False
            self.reply.setPlainText(shown)
            QTimer.singleShot(0,self.fit_reply)
        else:
            self.remember("ORION", shown)
            self.show_reply(shown)
        self.start_speech(Speech(spoken))
        self.refresh()

    def speech_ended(self, speech):
        self.speeches.discard(speech)
        speech.deleteLater()
        if self.speech is speech:
            self.speech = None
            self.muted = True
            self.release_microphone()

    def stop_speaking(self):
        if self.speech:
            speech, self.speech = self.speech, None
            self.muted = True       # don't start again in the middle of this answer
            speech.level.disconnect(self.set_level)
            speech.stop()
            self.release_microphone()

    def release_microphone(self):
        if self.voice and not self.speech:
            if self.voice.hold.is_set() and not self.settings.get("interrupt_voice",False):
                self.voice.ignore_until=time.monotonic()+0.32
            self.voice.playback=None
        self.set_level(0)
        if self.voice and not self.busy:
            self.voice.hold.clear()
        self.refresh()

    # ---------- Jobs the worker asks the window to do ----------
    def ask_yes_no(self, question, detail):
        """Called from the worker. Only a press on Yes counts; no answer means no."""
        def show(reply):
            if self.desktop_cancel is not None and self.desktop_cancel.is_set():
                reply(False)
                return
            self.on_confirm = reply
            self.question.setText(question)
            self.detail.setText(detail[:400])
            self.history_button.setChecked(False)
            self.confirm_box.show()
            self.no.setFocus()
            self.refresh()
            self.show_full()        # the Yes and No buttons are in the big window
        answer = self.desk.do(show, wait=90)
        if answer is None and not self.desk.closing.is_set():
            self.desk.do(lambda done: (self.confirmed(False), done()))
        return answer is True

    def confirmed(self, answer):
        reply, self.on_confirm = self.on_confirm, None
        self.confirm_box.hide()
        self.entry.setFocus()
        if reply:
            reply(answer)
        self.refresh()

    def capture(self, path):
        """Called from the worker. Saves to path, or returns a smaller JPEG for the AI."""
        self.desk.do(lambda done: (self.setWindowOpacity(0), self.mini.setWindowOpacity(0), done()))
        time.sleep(0.35)            # so ORION isn't in the picture

        def grab(done):
            try:
                picture = QGuiApplication.primaryScreen().grabWindow(0)
            finally:
                self.setWindowOpacity(1)
                self.mini.setWindowOpacity(1)
            if picture.isNull():
                done(None)
            elif path:
                done(picture.save(path, "PNG"))
            else:
                buffer = QBuffer()
                buffer.open(QBuffer.OpenModeFlag.WriteOnly)
                if picture.width() > 1600:
                    picture = picture.scaledToWidth(1600, Qt.SmoothTransformation)
                picture.save(buffer, "JPEG", 85)
                done(bytes(buffer.data().data()))
        return self.desk.do(grab)

    def clipboard(self, text):
        def use(done):
            board = QGuiApplication.clipboard()
            done(board.text() if text is None else board.setText(text))
        return self.desk.do(use) or ""

    def toggle_evening(self,on):
        self.settings.set("evening_mail",on)
        self.mail_ready=None
        self.mail_retry=0

    def accept_digest(self,result):
        self.mail_running=False
        if not self.settings.get("evening_mail",False):
            return
        if result is None:
            self.mail_retry=time.monotonic()+300
            if getattr(self,"mail_warning",None)!=datetime.now().date():
                self.mail_warning=datetime.now().date()
                self.tray.showMessage("ORION","Gmail summary delayed. I'll retry in five minutes.")
        else:
            self.mail_ready=result
            self.mail_retry=0

    def check_evening(self,now):
        from core import evening,google_link
        if (now.hour<19 or self.mail_done==now.date().isoformat() or self.mail_running
                or not self.settings.get("evening_mail",False) or time.monotonic()<self.mail_retry
                or self.voice_state=="listening" or not google_link.STORE.exists()):
            return
        if self.mail_ready and self.mail_ready[0]["day"]!=now.date().isoformat():
            self.mail_ready=None
        if not evening.due(now):
            return
        if self.mail_ready:
            evening.deliver(self,now)
            return
        self.mail_running=True
        def prepare():
            try:
                result=evening.prepare(now)
            except Exception:
                result=None
            self.mail_finished.emit(result)
        Thread(target=prepare,daemon=True).start()

    def check_reminders(self):
        from core import alerts, phone
        try:
            notice=alerts.reminders(list(self.tools.reminders.items))
            if notice:
                self.tray.showMessage("ORION  /  Reminder",notice)
                Thread(target=phone.flush,daemon=True).start()
        except Exception:
            pass
        if self.on_confirm or self.busy or self.speech or self.voice_state == "transcribing":
            return                  # wait for a quiet moment
        now=datetime.now()
        if self.settings.get("focus_hints",True) and getattr(self,"hint_hour",None)!=now.strftime("%Y%m%d%H"):
            self.hint_hour=now.strftime("%Y%m%d%H")
            hint=shortcuts.focus_hint(now)
            if hint:
                self.tray.showMessage("ORION",hint)
        due = self.tools.due_reminders()
        if due:
            text = "Sir, a reminder: " + "; ".join(due)
            if self.voice:
                self.voice.hold.set()
            self.busy = True
            self.fresh = False
            self.you.setText("Reminder")
            self.source.clear()
            self.come_forward()
            self.answer(text, text)
        else:
            self.check_evening(now)

    def come_forward(self):
        if self.mini.isVisible():
            return                  # the small circle is already on top
        if self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()
        QApplication.alert(self)

    @staticmethod
    def warm_up():
        try:
            engine()                # load the voice early, so the first reply is quick
        except Exception as error:
            print("ORION voice error:", error)

    def showEvent(self, event):
        super().showEvent(event)
        if sys.platform == "win32":     # dark title bar to match
            import ctypes
            on = ctypes.c_int(1)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                ctypes.c_void_p(int(self.winId())), 20, ctypes.byref(on), 4)

    def new_chat(self):
        self.stop_desktop()
        self.desktop_cancel = None
        self.busy = False
        self.number += 1            # ignore an answer that is still on its way
        if self.on_confirm:
            self.confirmed(False)
        self.stop_speaking()
        self.worker.load.emit([])
        self.chats.current = None
        self.log, self.fresh = [], True
        self.you.clear()
        self.source.clear()
        self.draw_timer.stop()
        self.show_reply("")
        self.history_button.setChecked(False)
        self.release_microphone()

    # ---------- Voice ----------
    def orb_clicked(self):
        if self.speech:
            if self.on_confirm or self.desktop_cancel is not None:
                return
            if self.busy:
                self.number+=1
                self.busy=False
                self.draw_timer.stop()
                self.partial=""
            if self.voice:
                self.voice.awake.set()
            self.stop_speaking()
            if not self.voice:
                self.start_voice()
        elif self.busy:
            return
        elif self.voice is None:
            self.start_voice()
        elif self.voice_state == "standby":
            self.voice.awake.set()

    def toggle_voice(self):
        if self.voice:
            self.stop_voice()
        else:
            self.start_voice()

    def choose_microphone(self):
        from PySide6.QtWidgets import QInputDialog, QMessageBox
        if self.voice:
            QMessageBox.information(self,"ORION","Turn voice off before changing microphones.")
            return
        try:
            import sounddevice
            names=["Windows default"]+list(dict.fromkeys(d["name"] for d in sounddevice.query_devices()
                                                         if d["max_input_channels"]))
        except Exception:
            QMessageBox.warning(self,"ORION","Windows microphone list unavailable.")
            return
        current=self.settings.get("mic_name","")
        name,ok=QInputDialog.getItem(self,"ORION","Microphone",names,
                                    names.index(current) if current in names else 0,False)
        if ok:
            self.settings.set("mic_name","" if name==names[0] else name)

    def set_language(self,code):
        self.settings.set("speech_language",code)
        if self.voice:
            self.voice.language=code

    def start_voice(self, listen=True):
        voice = self.voice = VoiceThread()
        voice.device_name=self.settings.get("mic_name","")
        voice.language=self.settings.get("speech_language","en")
        if listen:
            voice.awake.set()       # listen right away, without waiting for the name
        if self.busy or self.speech:
            voice.hold.set()
        if self.speech and self.settings.get("interrupt_voice",False):
            voice.playback=self.speech
        voice.interrupt.connect(self.interrupt_reply)
        voice.state.connect(self.voice_changed)
        voice.level.connect(self.mic_level)
        voice.heard.connect(self.heard)
        voice.failed.connect(self.voice_failed)
        self.voice_state = "loading"
        voice.start()
        self.refresh()

    def stop_voice(self):
        voice, self.voice, self.voice_state = self.voice, None, "off"
        for signal in (voice.interrupt, voice.state, voice.level, voice.heard, voice.failed):
            signal.disconnect()
        self.old_voice = voice      # keep it alive until it has finished
        voice.stop()
        self.set_level(0)
        self.refresh()

    def voice_changed(self, state):
        self.voice_state = state
        self.refresh()

    def mic_level(self, level):
        if not self.speech and not self.busy:
            self.set_level(level)

    def heard(self, text):
        if self.voice and not self.settings.get("follow_up",True):
            self.voice.awake.clear()
        if not self.busy:
            self.ask(text)

    def voice_failed(self, error):
        self.voice, self.voice_state = None, "off"
        print("ORION voice error:", error)
        self.show_reply(f"I couldn't start the microphone, Sir. You can still type.\n\n`{error}`")
        self.refresh()

    def closeEvent(self, event):
        self.stop_desktop()
        self.google_panel.timer.stop()
        self.tasks.timer.stop()
        self.reminder_timer.stop()
        self.desk.closing.set()
        self.worker.brain.local.rest()
        if self.speech:
            self.stop_speaking()
        for speech in list(self.speeches):
            speech.wait(2000)
        for voice in (self.voice, getattr(self, "old_voice", None)):
            if voice:
                voice.stop()
                voice.wait(5000)
        self.thread_.quit()
        self.thread_.wait(5000)
        self.tray.hide()
        self.mini.hide()
        event.accept()
        QApplication.quit()
