"""What the AI is allowed to do on this computer.

Safety rules:
- Files: only your Desktop, Documents, Downloads, Pictures, Videos and Music folders.
- Password and key files are never opened, and ORION can't change its own code.
- Deleting, moving, replacing, running programs, viewing the screen and shutting down
  always wait for you to press Yes. Deleted files go to the Recycle Bin.
"""
import base64
import ctypes
import difflib
import json
import os
import shutil
import subprocess
import threading
import time
import webbrowser
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote, urlparse

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
HOME = Path.home()
FOLDERS = [base / name for base in (HOME, HOME / "OneDrive")
           for name in ("Desktop", "Documents", "Downloads", "Pictures", "Videos", "Music")]
SKIP = {"node_modules", ".git", ".venv", "venv", "__pycache__", "site-packages", "AppData"}
TEXT = {".txt", ".md", ".py", ".c", ".cpp", ".h", ".ino", ".java", ".js", ".ts", ".html", ".css",
        ".json", ".csv", ".xml", ".yaml", ".yml", ".log", ".ipynb", ".cs", ".sql", ".toml", ".ini"}
PROGRAMS = {".exe", ".bat", ".cmd", ".com", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".msi",
            ".scr", ".reg", ".lnk", ".url", ".hta", ".jar", ".py", ".pyw", ".cpl", ".msc", ".pif"}
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class Refused(Exception):
    """Something ORION won't or can't do. The message is given to the AI."""


def powershell(script, *values, timeout=25):
    """Run a fixed script. Values travel as base64, so they can never act as code."""
    setup = "".join(
        f"$v{i}=[Text.Encoding]::Unicode.GetString([Convert]::FromBase64String("
        f"'{base64.b64encode(str(v).encode('utf-16le')).decode()}'));" for i, v in enumerate(values))
    setup = "[Console]::OutputEncoding=[Text.Encoding]::UTF8;$ErrorActionPreference='Stop';" + setup
    done = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", setup + script],
                          capture_output=True, timeout=timeout, creationflags=NO_WINDOW)
    if done.returncode:
        raise Refused(done.stderr.decode("utf-8", "replace").strip()[:300] or "Windows refused.")
    return done.stdout.decode("utf-8", "replace").strip()


def is_secret(path):
    name = path.name.lower()
    return (name.startswith((".env", "client_secret", "google.dpapi", "secrets", "id_rsa", "id_ed25519", "credentials")) or
            path.suffix.lower() in {".pem", ".key", ".pfx", ".kdbx", ".ppk"})


def safe_path(text, writing=False):
    path = Path(os.path.expandvars(os.path.expanduser(text.strip().strip('"'))))
    if not path.is_absolute():
        path = HOME / path
    path = path.resolve()
    if not any(path.is_relative_to(folder.resolve()) for folder in FOLDERS):
        raise Refused("That is outside the folders ORION may use (Desktop, Documents, Downloads, "
                      "Pictures, Videos, Music).")
    if is_secret(path):
        raise Refused("That looks like a password or key file, so ORION doesn't touch it.")
    if writing and (path.is_relative_to(ROOT) or ROOT.is_relative_to(path) or
                    any(path == folder.resolve() for folder in FOLDERS)):
        raise Refused("That location is protected.")
    return path


def spec(tool, about, /, **fields):
    """Describe a tool to the AI. Each field is (type, description)."""
    return {"type": "function", "name": tool, "description": about, "strict": True,
            "parameters": {"type": "object", "additionalProperties": False,
                           "required": list(fields),
                           "properties": {k: ({"type": "string", "enum": t} if isinstance(t, list)
                                              else {"type": t}) | {"description": d}
                                          for k, (t, d) in fields.items()}}}


SPECS = [
    spec("open_app", "Open an installed app by name.", name=("string", "App name")),
    spec("open_website", "Open a web page in the browser.", url=("string", "Full https address")),
    spec("find_files", "Find the user's files or folders by words in the name.",
         words=("string", "Words from the name")),
    spec("list_folder", "List what is inside a folder.", path=("string", "Such as ~/Downloads")),
    spec("open_file", "Open a file or folder in its normal app.", path=("string", "Full path")),
    spec("read_file", "Read a text or code file.", path=("string", "Full path")),
    spec("write_file", "Create a text or code file. Use ~/Documents unless told otherwise.",
         path=("string", "Full path"), content=("string", "Everything the file should contain")),
    spec("create_folder", "Create a folder.", path=("string", "Full path")),
    spec("move_file", "Move or rename a file or folder.", path=("string", "Current full path"),
         new_path=("string", "New full path, including the name")),
    spec("delete_file", "Move a file or folder to the Recycle Bin.", path=("string", "Full path")),
    spec("media", "Control music, video and volume.",
         action=(["play_pause", "next", "previous", "volume_up", "volume_down", "mute"], "Action")),
    spec("set_reminder", "Remind the user after some minutes. Works while ORION is open.",
         minutes=("number", "Minutes from now"), text=("string", "What to remind")),
    spec("list_reminders", "List waiting reminders."),
    spec("cancel_reminders", "Cancel reminders containing these words.",
         words=("string", "Words, or 'all'")),
    spec("draft_message", "Open a ready-written email or WhatsApp message. The user sends it.",
         app=(["email", "whatsapp"], "Where"), to=("string", "Email, or phone with country code, or empty"),
         subject=("string", "Email subject or empty"), text=("string", "The message")),
    spec("copy_text", "Put text on the clipboard.", text=("string", "Text")),
    spec("read_clipboard", "Read text the user has copied."),
    spec("take_screenshot", "Save a picture of the screen."),
    spec("look_at_screen", "See the screen, to help with what is on it."),
    spec("computer_status", "Battery level and free disk space."),
    spec("power", "Lock, sleep, restart or shut down the computer.",
         action=(["lock", "sleep", "restart", "shut_down"], "Action")),
    spec("remember", "Save a lasting fact or preference the user asks you to remember.",
         fact=("string", "One short sentence")),
    spec("forget", "Forget saved facts containing these words.", words=("string", "Words, or 'all'")),
]

STEPS = {"open_app": "Opening the app", "open_website": "Opening the page", "find_files": "Looking for files",
         "list_folder": "Checking the folder", "open_file": "Opening it", "read_file": "Reading the file",
         "write_file": "Writing the file", "look_at_screen": "Looking at your screen",
         "set_reminder": "Setting a reminder", "draft_message": "Preparing the message"}


class Notes:
    """A small list saved to a file, used for memory and reminders."""
    def __init__(self, name):
        self.path, self.lock = DATA / name, threading.Lock()
        try:
            self.items = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.items = []

    def save(self):
        DATA.mkdir(exist_ok=True)
        self.path.write_text(json.dumps(self.items, ensure_ascii=False, indent=1), encoding="utf-8")

    def add(self, item):
        with self.lock:
            self.items.append(item)
            self.save()

    def remove(self, test):
        with self.lock:
            gone = [i for i in self.items if test(i)]
            self.items = [i for i in self.items if not test(i)]
            if gone:
                self.save()
            return gone


class Tools:
    def __init__(self, confirm, screen, clipboard):
        # These three come from the window: ask Yes/No, capture the screen, use the clipboard
        self.confirm, self.screen, self.clipboard = confirm, screen, clipboard
        self.memory, self.reminders = Notes("memory.json"), Notes("reminders.json")
        self.apps = None
        self.private = False        # True once this question has read something private

    def run(self, tool, arguments):
        """Returns text, or a list holding an image, for the AI."""
        try:
            if tool not in {s["name"] for s in SPECS}:
                raise Refused("Unknown tool.")
            return getattr(self, tool)(**json.loads(arguments or "{}"))
        except Refused as reason:
            return f"Not done: {reason}"
        except Exception as error:
            return f"Not done: {type(error).__name__}: {error}"

    def must_confirm(self, question, detail=""):
        if not self.confirm(question, detail):
            raise Refused("the user said no.")

    # ---------- Apps and web ----------
    def open_app(self, name):
        if self.apps is None:
            found = json.loads(powershell("Get-StartApps | ConvertTo-Json -Compress") or "[]")
            self.apps = {a["Name"]: a["AppID"] for a in (found if isinstance(found, list) else [found])}
        wanted = name.lower().strip()
        wanted = {"vs code": "visual studio code", "vscode": "visual studio code",
                  "chrome": "google chrome", "edge": "microsoft edge"}.get(wanted, wanted)
        lower = {n.lower(): n for n in self.apps}
        matches = [n for n in lower if n == wanted] or \
                  sorted((n for n in lower if wanted in n and "uninstall" not in n), key=len) or \
                  difflib.get_close_matches(wanted, lower, 1, 0.7)
        if not matches:
            raise Refused(f"no installed app matches '{name}'.")
        real = lower[matches[0]]
        subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{self.apps[real]}"])
        return f"Opened {real}."

    def open_website(self, url):
        if urlparse(url).scheme not in ("http", "https"):
            raise Refused("only web addresses can be opened.")
        if self.private:            # stops a bad file from leaking what ORION has read
            self.must_confirm("Open this web page?", url)
        webbrowser.open(url)
        return "Opened."

    def draft_message(self, app, to, subject, text):
        if app == "email":
            link = f"mailto:{quote(to)}?subject={quote(subject)}&body={quote(text)}"
        else:
            number = "".join(c for c in to if c.isdigit())
            link = f"https://wa.me/{number}?text={quote(text)}"
        webbrowser.open(link) if app == "whatsapp" else os.startfile(link)
        return "The message is ready on screen. It is NOT sent: the user must press Send."

    # ---------- Files ----------
    def find_files(self, words):
        wanted, found, end = words.lower().split(), [], time.monotonic() + 8
        for folder in FOLDERS:
            for here, folders, files in os.walk(folder):
                folders[:] = [f for f in folders if f not in SKIP]
                for name in folders + files:
                    if all(w in name.lower() for w in wanted):
                        found.append(Path(here) / name)
                if len(found) >= 200 or time.monotonic() > end:
                    break
        def age(p):
            try:
                return -p.stat().st_mtime
            except OSError:
                return 0
        return "\n".join(map(str, sorted(found, key=age)[:20])) or "Nothing found."

    def list_folder(self, path):
        folder = safe_path(path)
        items = sorted(folder.iterdir(), key=lambda p: (p.is_file(), p.name.lower()))
        return "\n".join(p.name + ("" if p.is_file() else "/") for p in items[:100]) or "Empty."

    def open_file(self, path):
        path = safe_path(path)
        if not path.exists():
            raise Refused("it doesn't exist.")
        if path.suffix.lower() in PROGRAMS:
            self.must_confirm("Run this program?", str(path))
        os.startfile(str(path))
        return "Opened."

    def read_file(self, path):
        path = safe_path(path)
        if path.suffix.lower() not in TEXT:
            raise Refused("only text and code files can be read.")
        self.private = True
        text = path.read_text(encoding="utf-8", errors="replace")
        return text[:20000] + ("\n[cut here, the file is longer]" if len(text) > 20000 else "")

    def write_file(self, path, content):
        path = safe_path(path, writing=True)
        if path.suffix.lower() not in TEXT:
            raise Refused("only text and code files can be written.")
        if path.exists():
            self.must_confirm("Replace this file?", str(path))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return f"Saved to {path}"

    def create_folder(self, path):
        path = safe_path(path, writing=True)
        path.mkdir(parents=True, exist_ok=True)
        return f"Ready: {path}"

    def move_file(self, path, new_path):
        old, new = safe_path(path, writing=True), safe_path(new_path, writing=True)
        if not old.exists():
            raise Refused("it doesn't exist.")
        if new.exists():
            raise Refused("something already has that name.")
        self.must_confirm("Move or rename this?", f"{old}\n→ {new}")
        new.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(old), str(new))
        return f"Moved to {new}"

    def delete_file(self, path):
        path = safe_path(path, writing=True)
        if not path.exists():
            raise Refused("it doesn't exist.")
        self.must_confirm("Move this to the Recycle Bin?", str(path))
        kind = "Directory" if path.is_dir() else "File"
        powershell("Add-Type -AssemblyName Microsoft.VisualBasic;"
                   f"[Microsoft.VisualBasic.FileIO.FileSystem]::Delete{kind}"
                   "($v0,'OnlyErrorDialogs','SendToRecycleBin')", path)
        return "Moved to the Recycle Bin."

    # ---------- Computer ----------
    def media(self, action):
        key, times = {"play_pause": (0xB3, 1), "next": (0xB0, 1), "previous": (0xB1, 1),
                      "volume_up": (0xAF, 5), "volume_down": (0xAE, 5), "mute": (0xAD, 1)}[action]
        for _ in range(times):
            ctypes.windll.user32.keybd_event(key, 0, 0, 0)
            ctypes.windll.user32.keybd_event(key, 0, 2, 0)
        return "Done."

    def computer_status(self):
        disk = shutil.disk_usage(HOME)
        # SYSTEM_POWER_STATUS is four BYTEs followed by two DWORDs.
        status = (ctypes.c_uint32 * 3)()
        power = "Battery unavailable."
        if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
            ac, flags, percent = bytes(status)[:3]
            if percent <= 100 and not flags & 128:
                power = f"Battery at {percent} percent." + (" Plugged in." if ac == 1 else "")
        return (f"{power} "
                f"Disk: {disk.free // 10**9} GB free of {disk.total // 10**9} GB.")

    def power(self, action):
        if action != "lock":
            self.must_confirm(f"{action.replace('_', ' ').capitalize()} the computer?",
                              "Save your work first.")
        subprocess.Popen({"lock": ["rundll32.exe", "user32.dll,LockWorkStation"],
                          "sleep": ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"],
                          "restart": ["shutdown", "/r", "/t", "15"],
                          "shut_down": ["shutdown", "/s", "/t", "15"]}[action],
                         creationflags=NO_WINDOW)
        return "Done." if action in ("lock", "sleep") else "It will happen in 15 seconds."

    def copy_text(self, text):
        self.clipboard(text)
        return "Copied."

    def read_clipboard(self):
        self.private = True
        return self.clipboard(None)[:10000] or "The clipboard has no text."

    def take_screenshot(self):
        folder = HOME / "Pictures" / "ORION"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"screenshot_{datetime.now():%Y%m%d_%H%M%S}.png"
        if not self.screen(str(path)):
            raise Refused("the screen could not be captured.")
        return f"Screenshot saved to {path}"

    def look_at_screen(self):
        self.must_confirm("Let ORION see your screen?",
                          "One picture of it is sent to OpenAI. Hide anything private first.")
        picture = self.screen(None)
        if not picture:
            raise Refused("the screen could not be captured.")
        self.private = True
        return [{"type": "input_image", "detail": "high",
                 "image_url": "data:image/jpeg;base64," + base64.b64encode(picture).decode()}]

    # ---------- Reminders and memory ----------
    def set_reminder(self, minutes, text):
        if not 0 < minutes <= 60 * 24 * 30:
            raise Refused("choose between 1 minute and 30 days.")
        due = datetime.now() + timedelta(minutes=minutes)
        self.reminders.add({"due": due.isoformat(), "text": text})
        return f"Reminder set for {due:%A %I:%M %p}. It only works while ORION is open."

    def list_reminders(self):
        return "\n".join(f"{datetime.fromisoformat(r['due']):%A %I:%M %p}: {r['text']}"
                         for r in self.reminders.items) or "No reminders."

    def cancel_reminders(self, words):
        key = words.strip().casefold()
        if not key:
            return "Which reminder should I cancel?"
        matches = [r for r in self.reminders.items if key=="all" or key in r["text"].casefold()]
        if not matches:
            return "No matching reminders."
        detail = "\n".join(r["text"][:120] for r in matches[:8])
        if not self.confirm(f"Cancel {len(matches)} matching reminder(s)?", detail):
            return "No reminders cancelled."
        gone = self.reminders.remove(lambda r: r in matches)
        return f"Cancelled {len(gone)}."

    def due_reminders(self):
        now = datetime.now().isoformat()
        return [r["text"] for r in self.reminders.remove(lambda r: r["due"] <= now)]

    def remember(self, fact):
        if self.private:
            self.must_confirm("Remember this?", fact)
        self.memory.add(fact[:300])
        return "Saved."

    def forget(self, words):
        if not words.strip() or not self.confirm("Delete matching memories?", words):
            return "No memories deleted."
        return f"Forgot {len(self.memory.remove(lambda f: words == 'all' or words.lower() in f.lower()))}."
