"""Things ORION keeps between sessions: settings, chats, and starting with Windows."""
import json
import os
import sys
import uuid
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
MOST_CHATS = 200
CONTINUE_WITHIN = timedelta(hours=12)       # reopen the last chat if it is this recent


def load(name, default):
    try:
        return json.loads((DATA / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def save(name, value):
    """Write to a spare file first, so a crash can't damage the real one."""
    try:
        DATA.mkdir(exist_ok=True)
        spare = DATA / (name + ".new")
        spare.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        os.replace(spare, DATA / name)
    except OSError as error:
        print("ORION could not save:", error)


class Settings:
    def __init__(self):
        self.values = load("settings.json", {})

    def get(self, name, default=None):
        return self.values.get(name, default)

    def set(self, name, value):
        self.values[name] = value
        save("settings.json", self.values)


class Chats:
    """Each chat is {id, title, when, log}. A log line is [who, time, text]."""
    def __init__(self):
        self.items = load("chats.json", [])
        self.current = None

    def newest_first(self):
        return sorted(self.items, key=lambda c: c["when"], reverse=True)

    def find(self, chat_id):
        return next((c for c in self.items if c["id"] == chat_id), None)

    def recent(self):
        newest = self.newest_first()[:1]
        if newest and datetime.now() - datetime.fromisoformat(newest[0]["when"]) < CONTINUE_WITHIN:
            return newest[0]
        return None

    def update(self, log):
        """Save the chat that is open now. It gets its title from your first message."""
        if not any(who == "You" for who, _, _ in log):
            return
        chat = self.find(self.current)
        if chat is None:
            first = next(text for who, _, text in log if who == "You")
            chat = {"id": uuid.uuid4().hex[:8], "title": " ".join(first.split())[:60]}
            self.items.append(chat)
            self.current = chat["id"]
        chat["log"], chat["when"] = [list(line) for line in log], datetime.now().isoformat()
        self.items = self.newest_first()[:MOST_CHATS]
        save("chats.json", self.items)

    def delete(self, chat_id):
        self.items = [c for c in self.items if c["id"] != chat_id]
        if self.current == chat_id:
            self.current = None
        save("chats.json", self.items)


def memory_from(log):
    """Turn a saved chat back into what the AI needs to carry on."""
    from core.commands import OFFLINE
    from core.automation import ASK
    from core.desktop_job import matches
    turns = []
    for (who, _, asked), (next_who, _, answered) in zip(log, log[1:]):
        if who == "You" and next_who in ("Buddy","ORION") and not OFFLINE.fullmatch(asked.strip()) and not ASK.fullmatch(asked.strip()) and not matches(asked):
            turns += [{"role": "user", "content": asked}, {"role": "assistant", "content": answered}]
    return turns[-12:]


# ---------- Start with Windows ----------
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def starts_with_windows():
    if sys.platform != "win32":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return bool(winreg.QueryValueEx(key, "Buddy")[0])
    except OSError:
        return False


def start_with_windows(on):
    """Only changes your own Windows account. Also visible in Task Manager > Startup apps."""
    if sys.platform != "win32":
        return
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if on:
            program = ROOT / ".venv" / "Scripts" / "pythonw.exe"
            winreg.SetValueEx(key, "Buddy", 0, winreg.REG_SZ,
                              f'"{program}" "{ROOT / "buddy.py"}" --small')
        else:
            try:
                winreg.DeleteValue(key, "Buddy")
            except FileNotFoundError:
                pass
