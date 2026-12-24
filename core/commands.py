"""Things ORION can do on the computer. Anything else goes to the AI."""
import ctypes
from core.organizer import Organizer
import os
import re
import subprocess
import webbrowser
from pathlib import Path
from datetime import datetime
from urllib.parse import quote_plus

APPS = {
    "notepad": ["notepad.exe"],
    "calculator": ["calc.exe"],
    "chrome": ["cmd", "/c", "start", "", "chrome"],
    "edge": ["cmd", "/c", "start", "", "msedge"],
    "file explorer": ["explorer.exe"],
    "paint": ["cmd", "/c", "start", "", "mspaint"],
    "spotify": ["cmd", "/c", "start", "", "spotify:"],
    "settings": ["cmd", "/c", "start", "", "ms-settings:"],
}
SITES = {
    "maps": "https://maps.google.com",
    "youtube music": "https://music.youtube.com",
    "instagram": "https://www.instagram.com",
    "chatgpt": "https://chatgpt.com",
    "google drive": "https://drive.google.com",
    "netflix": "https://www.netflix.com",
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "gmail": "https://mail.google.com",
    "whatsapp": "https://web.whatsapp.com",
    "github": "https://github.com",
}
SAME_AS = {"you tube": "youtube", "uoutube": "youtube", "youtube.com": "youtube",
           "youtube app": "youtube", "youtube website": "youtube", "google maps": "maps",
           "chat gpt": "chatgpt", "what's app": "whatsapp", "whats app": "whatsapp",
           "google chrome": "chrome", "browser": "chrome", "microsoft edge": "edge",
           "files": "file explorer", "explorer": "file explorer", "calc": "calculator",
           "whatsapp web": "whatsapp"}

HELP = """Here is what I can do, Sir.

- **YouTube:** "Play Jealousy by Baaghi", "pause music", "resume music", "play the next result". Say ORION first during playback.
- **Song names:** "Remember song my favourite as Jealousy by Baaghi", then "play my favourite on YouTube".
- **Workflows:** "Save workflow study to open Notepad then start focus for 25 minutes", "run workflow study", "list workflows".
- **Voice:** Say ORION, then your request. Say "standby" to end follow-ups.
- **Sequences:** "Open Notepad then search YouTube for Python then start focus for 25 minutes"
- **Preferences:** "show my memories" or "forget memory coffee"
- **Organizer:** Say "show shortcuts" for routines, focus sessions, notes and tasks.
- **Local commands:** "brief me", "system status", "open YouTube and Calculator"
- **Apps and web:** open any app or website, search Google or YouTube
- **Files:** find, open, read, write, move and delete files
- **Daily help:** reminders, email and WhatsApp drafts, live weather and news
- **Computer:** music, volume, screenshots, battery, lock and shut down
- **Memory:** "remember that my exam is on Monday"
- **See:** "look at my screen and help me with this error\""""

WINDOWS_OPEN = {"list windows", "show open windows", "show me open windows",
                "what windows are open", "what is open", "what's open", "show open applications"}
ACTIVE = {"active window", "which window is active", "what am i currently using"}


OFFLINE = re.compile(r"^(?:(?:hey |ok |okay )?orion[, ]+)?(?:please )?(?:ask gemma|ask locally|answer offline)\b[\s,:.-]*(.*)$",re.I|re.S)


def tidy(text):
    text = re.sub(r"[?!.,]+(?=\s|$)", "", text.lower()).strip()
    text = re.sub(r"^(hey |ok |okay )?orion\s+", "", text)
    text = re.sub(r"^(please|kindly|can you|could you|would you)\s+", "", text)
    return re.sub(r"\s+", " ", text).strip()


class Commands:
    def __init__(self, tools=None):
        self.tools = tools
        self.book = Organizer()

    def run(self, text, previous=""):
        """Do the action and return a message, or return None if it isn't a command."""
        command = tidy(text)
        if self.tools:
            answer = self.book.handle(text,command,self.tools,previous,APPS.keys() | SITES.keys(),SAME_AS,self.run)
            if answer is not None:
                return answer
        if command in {"what time is it", "time", "tell me the time", "what is the time"}:
            return f"It's {datetime.now():%I:%M %p}, Sir."
        if self.tools and command in {"system status", "system report", "check my pc", "battery status"}:
            return self.tools.run("computer_status", "{}")
        if self.tools and command in {"briefing", "daily briefing", "morning briefing",
                                      "give me a briefing", "give me my briefing", "brief me"}:
            now = datetime.now()
            items = sorted(self.tools.reminders.items, key=lambda r: r["due"])
            next_up = "No reminders pending."
            if items:
                due = datetime.fromisoformat(items[0]["due"])
                next_up = f"Next reminder, {due:%A %d %B at %I:%M %p}. {items[0]['text']}"
            pending = self.book.entries("task")
            if pending:
                next_up += f" You have {len(pending)} pending. First task, {pending[-1][1]}."
            status = self.tools.run("computer_status", "{}")
            if status.startswith("Not done"):
                status = "System status unavailable."
            return f"Sir, it's {now:%I:%M %p on %A, %d %B}. {status} {next_up}"

        command = re.sub(r"^(?:please|kindly)\s+|\s+please$", "", command)
        command = re.sub(r"^(.+?) (?:kholo|khol do)$", r"open \1", command)
        command = re.sub(r"^open (.+?) (?:for me|now)$", r"open \1", command)
        opening = re.fullmatch(r"(?:open|launch|start|go to|take me to)(?: my| the)? (.+)", command)
        if opening:
            parts = re.split(r" (?:and then|and|then) (?:open )?", opening[1])
            if len(parts) > 1:
                names = [SAME_AS.get(part, part) for part in parts]
                if len(names) > 5 or not all(n in APPS or n in SITES for n in names):
                    return None
                answers = []
                for n in dict.fromkeys(names):
                    try:
                        answers.append(self.run("open " + n))
                    except OSError:
                        answers.append(f"Couldn't open {n}.")
                return " ".join(answers)
            name = SAME_AS.get(opening[1], opening[1])
            if name == "project folder":
                folder = Path.home() / "Documents" / "ProjectX"
                folder.mkdir(parents=True, exist_ok=True)
                os.startfile(str(folder))
                return "Project folder opened, Sir."
            if name in APPS:
                subprocess.Popen(APPS[name])
                return f"Opening {name.title()}, Sir."
            if name in SITES:
                if not webbrowser.open(SITES[name]):
                    return "I couldn't launch your browser, Sir."
                return f"Opening {name.title()}, Sir."

        search = re.fullmatch(r"search (google|youtube) for (.+)", command)
        if search:
            base = {"google": "https://www.google.com/search?q=",
                    "youtube": "https://www.youtube.com/results?search_query="}[search[1]]
            webbrowser.open(base + quote_plus(search[2]))
            return f"Searching {search[1].title()} for {search[2]}, Sir."

        if command in {"help", "show commands", "what can you do"}:
            return HELP
        if command in WINDOWS_OPEN:
            return self.open_windows()
        if command in ACTIVE:
            user32 = ctypes.windll.user32
            return f"You are using: {self.title(user32.GetForegroundWindow()) or 'an unnamed window'}"
        return None

    @staticmethod
    def title(handle):
        user32 = ctypes.windll.user32
        user32.GetWindowTextLengthW.argtypes = [ctypes.c_void_p]
        user32.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
        buffer = ctypes.create_unicode_buffer(user32.GetWindowTextLengthW(handle) + 1)
        user32.GetWindowTextW(handle, buffer, len(buffer))
        return buffer.value.strip()

    def open_windows(self):
        user32, titles = ctypes.windll.user32, []
        user32.IsWindowVisible.argtypes = [ctypes.c_void_p]

        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_ssize_t)
        def collect(handle, _):
            if user32.IsWindowVisible(handle) and self.title(handle):
                titles.append(self.title(handle))
            return True

        user32.EnumWindows(collect, 0)
        return f"You have {len(titles)} windows open, Sir.\n\n" + "\n".join(f"- {t}" for t in titles)
