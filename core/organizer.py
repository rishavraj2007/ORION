"""Local personal organizer. Stored text never becomes an executable command."""
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from core.store import DATA

MEDIA = {"volume up":"volume_up", "turn up the volume":"volume_up",
         "volume down":"volume_down", "turn down the volume":"volume_down",
         "toggle mute":"mute", "play pause":"play_pause", "pause music":"play_pause",
         "resume music":"play_pause", "next song":"next", "previous song":"previous"}
NUMBERS = dict(zip("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split(), range(1,21)))
NUMBERS.update({"a":1, "an":1, "twenty five":25, "thirty":30, "forty five":45, "sixty":60})
HELP = """Try these commands, Sir.

**Autonomy**
- Plan my day
- Automation status
- Ask Nemotron to draft a revision plan
- Work on a report about solar panels
- Every day at 7 PM prepare five Python exercises

Use Automatic tasks to run local work once, daily or weekly.

**Local answer**
- Ask Gemma to explain electric motors
- Answer offline: What is a transistor?

These questions run independently and stay in local chat history.

**Desktop help**
- Look at my screen and explain the error
- Look at my screen and compose in Notepad: summarize the visible instructions
- Look at my screen and control Calculator to add two and three
- Ask OpenAI for a second opinion
- Inspect Calculator
- Click Seven in Calculator
- Control Calculator to add two and three
- Write in Notepad: My project plan
- Compose in Notepad: A short report about solar panels

Use one open window title. Screen help uses a single primary screen image locally. Stop task prevents the next step. Check an app's result before relying on it.

**Routines**
- Create routine study to open Notepad and Calculator
- Run routine study
- List routines

**Focus and reminders**
- Start focus for 25 minutes
- Remind me in 2 hours to submit my assignment
- List reminders

**Personal organizer**
- Add task finish my project
- List tasks
- Complete task 1
- Reopen task 1
- Take a note: Project meeting on Friday
- Find notes about project
- Read my last note
- Save that as a note

**Computer**
- Volume up, volume down, toggle mute, next song
- Brief me, system status, what time is it
- Open YouTube and Calculator

Notes, tasks and routines are saved locally. Keep ORION running for reminders."""


class Organizer:
    def __init__(self, folder=DATA):
        self.folder = Path(folder)

    def query(self, sql, values=()):
        self.folder.mkdir(exist_ok=True, parents=True)
        with closing(sqlite3.connect(self.folder / "organizer.sqlite")) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS entries(id INTEGER PRIMARY KEY, kind TEXT, body TEXT, done INTEGER DEFAULT 0, created TEXT DEFAULT CURRENT_TIMESTAMP)")
            db.execute("CREATE TABLE IF NOT EXISTS routines(name TEXT PRIMARY KEY, targets TEXT)")
            return db.execute(sql, values).fetchall()

    def entries(self, kind, words="", done=0):
        return self.query("SELECT id,body FROM entries WHERE kind=? AND done=? AND instr(lower(body),lower(?))>0 ORDER BY id DESC",
                          (kind, done, words))

    def routines(self):
        return [(name,json.loads(value)) for name,value in self.query("SELECT name,targets FROM routines ORDER BY name")]

    def add(self, kind, body):
        if not body.strip():
            return "Please include some text."
        ident = self.query("INSERT INTO entries(kind,body) VALUES(?,?) RETURNING id",(kind,body.strip()))[0][0]
        return f"{kind.title()} {ident} saved locally, Sir."

    def handle(self, raw, cmd, tools, previous, apps, aliases, launch):
        if cmd in {"show shortcuts", "organizer help", "routine help"}:
            return HELP
        if cmd in MEDIA:
            return tools.media(MEDIA[cmd])
        if cmd in {"list reminders","show reminders","my reminders","what are my reminders"}:
            return tools.list_reminders()
        duration = re.fullmatch(r"(start focus|start a focus session|focus|start a timer|set a timer|set timer|remind me) (?:for |in )?([a-z ]+?|[0-9]+)[ -](minutes?|hours?|mins?)(?: to (.+))?",cmd)
        if duration:
            typ, value, unit, detail = duration.groups()
            n = int(value) if value.isdigit() and len(value)<=5 else NUMBERS.get(value,0)
            minutes = n * (60 if unit.startswith("hour") else 1)
            if not 1 <= minutes <= 43200:
                return "Use a duration between one minute and thirty days."
            if typ == "remind me" and not detail:
                return "What should I remind you about?"
            label = detail or ("Focus session complete. Time for a break." if "focus" in typ else "Time is up.")
            return tools.set_reminder(minutes,label)
        if cmd in {"start focus","start focus mode","start a focus session"}:
            return tools.set_reminder(25,"Focus session complete. Time for a break.")
        if cmd in {"save that as a note","save your last answer","save last answer"}:
            return self.add("note",previous) if previous else "There is no previous answer in this chat."
        text = re.sub(r"^(?:(?:hey|ok|okay)[, ]+)?orion[, ]+", "", raw.strip(), flags=re.I)
        text = re.sub(r"^(?:please|kindly|can you|could you) +","",text,flags=re.I)
        entry = re.fullmatch(r"(take a note|make a note|save a note|note down|add task|add a task|add to my to.do list)[: ,]+(.+)",text,re.I|re.S)
        if entry:
            return self.add("note" if "note" in entry[1].lower() else "task",entry[2])
        if cmd in {"my tasks","list tasks","show tasks","show my tasks","what's on my list","completed tasks"}:
            items = self.entries("task",done=int(cmd=="completed tasks"))
            return "\n".join(f"Task {i}. {body}" for i,body in items) or "No matching tasks, Sir."
        match = re.fullmatch(r"(complete|finish|reopen|mark) task (?:number )?(\w+)(?: as done| done)?",cmd)
        if match:
            ident = int(match[2]) if match[2].isdigit() and len(match[2])<10 else NUMBERS.get(match[2])
            done = int(match[1]!="reopen")
            if not self.query("UPDATE entries SET done=? WHERE kind='task' AND id=? RETURNING id",(done,ident)):
                return "I couldn't find that task."
            return f"Task {ident} " + ("completed." if done else "reopened.")
        find = re.fullmatch(r"(?:find|search)(?: my)? notes(?: about| for)? (.+)",cmd)
        if find or cmd in {"list notes","show notes","my notes","read my last note","last note"}:
            items = self.entries("note",find[1] if find else "")
            limit = 1 if "last note" in cmd and not find else 10
            return "\n".join(f"Note {i}. {body}" for i,body in items[:limit]) or "No matching notes."
        if cmd in {"list routines","my routines","show routines"}:
            return "\n".join(f"{name.title()} opens {', '.join(targets)}." for name,targets in self.routines()) or "No routines saved. Say create routine study to open Notepad and Calculator."
        routine = re.fullmatch(r"(?:create|save) (?:a )?routine (?:called )?([\w -]{1,40}?) (?:to |that )?open(?:s)? (.+)",cmd)
        if routine:
            name, targets = routine.groups()
            names = [aliases.get(n,n) for n in re.split(r" (?:and|then) (?:open )?",targets)]
            if len(names)>5 or not all(n in apps for n in names):
                return "Use up to five supported apps or sites. Nothing was saved."
            if not self.query("INSERT OR IGNORE INTO routines VALUES(?,?) RETURNING name",(name,json.dumps(list(dict.fromkeys(names))))):
                return "That routine already exists. Choose a different name."
            return f"Saved. Say run routine {name}."
        run = re.fullmatch(r"(?:run|start) (?:my )?routine (.+)",cmd)
        if run:
            targets = dict(self.routines()).get(run[1])
            if not targets or len(targets)>5 or not all(n in apps for n in targets):
                return "No matching supported routine. Say list routines."
            return launch("open " + " and ".join(targets))
        if cmd.startswith(("create routine ", "save routine ", "run routine ")):
            return "Say create routine study to open Notepad and Calculator, or run routine study."
        return None
