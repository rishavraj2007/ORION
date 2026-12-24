"""Explicit local preferences and bounded sequences of routine commands."""
import re
import webbrowser
from datetime import datetime
from urllib.parse import quote_plus
from core.commands import APPS, SITES, SAME_AS, tidy
from core.organizer import NUMBERS
from core.store import load, save

SEARCH = {
    "youtube":"https://www.youtube.com/results?search_query=",
    "google":"https://www.google.com/search?q=",
    "github":"https://github.com/search?q=",
    "maps":"https://www.google.com/maps/search/?api=1&query=",
    "wikipedia":"https://en.wikipedia.org/wiki/Special:Search?search=",
    "google drive":"https://drive.google.com/drive/search?q=",
}
PERSONAL = re.compile(r"^(?:remember that |forget (?:that |memory )|what do you remember about me$|show my memories$|call me )")
def action(step):
    match = re.fullmatch(r"(?:open|launch|start) (.+)",step)
    if match:
        target = re.sub(r" (?:mate|please)$", "", match[1])
        name = SAME_AS.get(target,target)
        if name in APPS or name in SITES:
            return "open", name
    match = re.fullmatch(r"(?:start )?focus(?: for ([\w -]+) minutes?)?",step)
    if match:
        value = (match[1] or "25").replace("-"," ")
        minutes = int(value) if re.fullmatch("[0-9]{1,3}",value) else NUMBERS.get(value,0)
        if 1 <= minutes <= 180:
            return "focus", minutes
    match = re.fullmatch(r"search (.+?) for (.+)",step)
    if not match:
        rev = re.fullmatch(r"(?:search(?: for)?|find) (.+) on (.+)",step)
        if not rev:
            return
        site, query = rev[2],rev[1]
    else:
        site, query = match.groups()
    site = SAME_AS.get(site,site)
    if site in SEARCH:
        return "search", (site,query)

def plan(text):
    cmd = tidy(text)
    from core.music import song,CONTROLS
    from core.flows import route
    workflow=route(cmd)
    if workflow:
        return [("workflow",workflow)]
    control=CONTROLS.get(re.sub(r" (mate|please)$","",cmd))
    if control:
        return [("media",control)]
    if cmd.startswith("remember song "):
        return [("alias",cmd)]
    track=song(cmd)
    if track and ("youtube" in cmd or "you tube" in cmd or " by " in cmd or cmd.startswith("play the song ")):
        return [("music",track)]
    if cmd.startswith(("open youtube and play ","open youtube then play ","open you tube and play ")) and not track:
        return "unsupported"
    if PERSONAL.match(cmd):
        return "personal"
    if cmd in {"start focus", "start a focus session", "start focus mode"}:
        return [("focus",25)]
    if not re.match(r"^(?:open|launch|start|focus|search|find) ",cmd):
        return
    parts = re.split(r" (?:and )?then ",cmd)
    actions = [action(part) for part in parts]
    if len(parts)>1 and (len(parts)>5 or not all(actions)):
        return "unsupported"
    return actions if all(actions) else None

def perform(plan, text, commands, tools):
    if isinstance(plan,list) and plan[0][0]=="music":
        from core.music import Player
        if not hasattr(commands,"player"):
            commands.player=Player()
        return commands.player.start(plan[0][1])
    if isinstance(plan,list):
        kind,value=plan[0]
        if kind=="workflow":
            from core.flows import handle
            return handle(value,commands,tools)
        if kind=="alias":
            from core.music import alias
            return alias(value)
        if kind=="media":
            if not hasattr(commands,"player"):
                return "Ask me to play a song on YouTube first."
            return commands.player.control(value)
    if plan == "unsupported":
        return "Nothing started. Chain up to five known apps, site searches or focus timers with 'then'."
    if plan == "personal":
        cmd = tidy(text)
        facts = tools.memory.items
        if cmd in {"show my memories","what do you remember about me"}:
            return "\n".join(facts) or "No saved preferences yet."
        if cmd.startswith("forget "):
            words = cmd.split(" ",2)[2].strip()
            return tools.forget(words) if words else "Which memory?"
        fact = re.sub(r"^.*?\bremember that ", "", text.strip(),flags=re.I).rstrip(".!?")
        if len(fact)>300 or re.search(r"\b(password|passcode|secret|pin|otp|token|api key|card number)\b",fact,re.I):
            return "Use a short preference without sensitive information."
        if fact.casefold() in {f.casefold() for f in facts}:
            return "Already remembered."
        return tools.remember(fact)
    results=[]
    for kind,value in plan:
        if kind=="search":
            site,query=value
            ok=webbrowser.open(SEARCH[site]+quote_plus(query))
            result=f"Searching {site} for {query}." if ok else "Browser unavailable."
        else:
            try:
                result=commands.run("open "+value if kind=="open" else f"start focus for {value} minutes")
            except OSError:
                result="Couldn't start "+str(value)+"."
            ok=bool(result and not result.startswith(("I couldn't","Not done","Couldn't")))
        results.append(result or "Unavailable.")
        if not ok:
            break
    return "\n".join(results)

def focus_hint(now, started=False):
    # Only hour and dates of focus starts, never task text.
    data=load("focus_hours.json",{})
    key=str(now.hour)
    today=now.date().isoformat()
    days=data.get(key,[])
    if started:
        if today not in days:
            data[key]=(days+[today])[-5:]
            save("focus_hours.json",data)
    elif 8<=now.hour<21 and today not in days and len(days)>=3 and data.get("hint")!=today:
        data["hint"]=today
        save("focus_hours.json",data)
        return "You often focus around now. Say Plan my day to check your next free slot."
