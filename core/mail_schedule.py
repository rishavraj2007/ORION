"""One-way inbox -> private calendar. Never follow email links, reply, RSVP, edit or delete."""
import base64
import hashlib
import re
import sqlite3
from contextlib import closing
from datetime import date,datetime,time,timedelta,timezone
from html.parser import HTMLParser
from zoneinfo import ZoneInfo
from core.google_link import MAIL,EVENTS,STORE,clean,plain,Notice

LOCAL=ZoneInfo("Asia/Kolkata")
QUERY=("in:inbox newer_than:30d -in:spam -in:trash -in:sent "
       "{is:important is:starred meeting deadline invitation interview appointment "
       "submission assignment subject:due subject:exam subject:schedule subject:webinar filename:ics}")
MEET=re.compile(r"\b(meeting|interview|appointment|invitation|conference call|standup|scheduled call|webinar|exam)\b",re.I)
DUE=re.compile(r"\b(deadline|due (?:by|on|at|date|tomorrow|today)|submission date|last date|submit (?:by|before)|applications? close|payment due|assignment due|due:)\b",re.I)
CHANGE=re.compile(r"\b(cancelled|canceled|cancellation|rescheduled?|postponed?|extended|changed|updated invitation|tentative|declined|proposed|optional|no longer|ignore previous|not confirmed|availability)\b",re.I)
MONTH=r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
DAY=re.compile(r"\b(?:today|tomorrow|20\d{2}-\d\d-\d\d|(?:\d{1,2}(?:st|nd|rd|th)?[ -]+"+MONTH+"|"+MONTH+r"[ -]+\d{1,2}(?:st|nd|rd|th)?)(?:[, -]+20\d{2})?)\b",re.I)
CLOCK=re.compile(r"(?<![\d:+-])(?:[01]?\d|2[0-3])(?::[0-5]\d\s*(?:[ap]\.?m\.?)?|\s*[ap]\.?m\.?)(?!\w)",re.I)
ZONES={"UTC":"UTC","GMT":"UTC","IST":"Asia/Kolkata","PT":"America/Los_Angeles","ET":"America/New_York"}
ZONE=re.compile(r"\b(IST|GMT|UTC|PT|ET|PST|PDT|CST|CDT|EST|EDT|MST|MDT|BST|CET|CEST|JST|AEST|AEDT|SGT|HKT)\b",re.I)
REVIEW="Review in Gmail"

class Visible(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hidden=0
        self.words=[]
    def handle_starttag(self,tag,attrs):
        if tag in ("script","style","head","blockquote"):
            self.hidden+=1
        elif tag in ("br","p","div","tr","li"):
            self.words.append("\n")
    def handle_endtag(self,tag):
        if tag in ("script","style","head","blockquote"):
            self.hidden=max(0,self.hidden-1)
    def handle_data(self,data):
        if not self.hidden:
            self.words.append(data)

def parts(part):
    yield part
    for child in part.get("parts",[]):
        yield from parts(child)

def decoded(part):
    return base64.urlsafe_b64decode(part.get("body",{}).get("data","")+"===")

def invitation(data):
    from icalendar import Calendar
    cal=Calendar.from_ical(data)
    events=cal.walk("VEVENT")
    if len(events)!=1 or str(cal.get("METHOD","")).upper() not in ("REQUEST","PUBLISH",""):
        return None
    e=events[0]
    if any(k in e for k in ("RRULE","RECURRENCE-ID","RDATE")) or str(e.get("STATUS","")).upper() not in ("CONFIRMED",""):
        return None
    if int(e.get("SEQUENCE",0))>0:
        return None
    start=e.decoded("DTSTART")
    if not isinstance(start,datetime) or not start.tzinfo:
        return None
    end=e.decoded("DTEND") if "DTEND" in e else start+e.get("DURATION",None).dt if "DURATION" in e else start+timedelta(hours=1)
    if not end.tzinfo or not timedelta(0)<end-start<=timedelta(hours=12):
        return None
    return ("Meeting",start.astimezone(LOCAL),end.astimezone(LOCAL),str(e.get("UID","")))

def parse_text(subject,body,received):
    from dateutil.parser import parse
    body=re.split(r"(?im)^\s*(?:On .+ wrote:|From:|>+|---+|unsubscribe\b)",body)[0]
    body=re.sub(r"https?://\S+"," ",body)[:5000]
    text=clean(subject+" "+body)
    if not (MEET.search(text) or DUE.search(text)):
        return "No schedule"
    if CHANGE.search(text) or re.search(r"\b(?:every|weekly|monthly|daily|choose a slot|register now|book a|if interested|apply now|join us|sale ends|discount)\b",text,re.I):
        return REVIEW
    if re.search(r"\b\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}\b|(?:GMT|UTC)\s*[+-]|\b(?:noon|midnight|EOD|COB)\b",text,re.I):
        return REVIEW
    if bool(MEET.search(text))==bool(DUE.search(text)):
        return REVIEW
    kind="Meeting" if MEET.search(text) else "Deadline"
    zones=set(z.upper() for z in ZONE.findall(text))
    if len(zones)>1 or zones.difference(ZONES):
        return REVIEW
    zone=ZoneInfo(ZONES[next(iter(zones))]) if zones else LOCAL
    base=received.astimezone(zone).date()
    days=set()
    for match in DAY.finditer(text):
        d=match[0].lower()
        if d in ("today","tomorrow"):
            days.add(base+timedelta(days=int(d=="tomorrow")))
        else:
            d=re.sub(r"(?<=\d)(st|nd|rd|th)\b","",d)
            parsed=parse(d,default=datetime.combine(base,time())).date()
            if not re.search(r"20\d{2}",d) and base.month==12 and parsed.month==1:
                parsed=parsed.replace(year=base.year+1)
            days.add(parsed)
    if len(days)!=1:
        return REVIEW
    day=days.pop()
    text=DAY.sub(" DATE ",text)
    clocks=list(CLOCK.finditer(text))
    if not clocks:
        if re.search(r"\b(?:from|until|at|before)\s+\d+|\d+\s*(?:hours?|hrs?)\b",text,re.I):
            return REVIEW
        if kind=="Deadline" and not re.search(r"\b(?:at|by)\s*\d{1,2}\b(?!\s*"+MONTH+r")",text,re.I):
            return (kind,day,day+timedelta(days=1),"")
        return REVIEW
    if len(clocks)>2 or re.search(r"\b\d{1,2}\s*(?:-|–|to)\s*\d{1,2}[: ]",text,re.I):
        return REVIEW
    times=[datetime.combine(day,parse(t[0]).time(),zone) for t in clocks]
    start=times[0]
    end=start+timedelta(minutes=60 if kind=="Meeting" else 15)
    if len(times)==2 and times[0]!=times[1]:
        if kind!="Meeting" or text[clocks[0].end():clocks[1].start()].strip().lower() not in ("-","–","—","to"):
            return REVIEW
        end=times[1]
        if not timedelta(0)<end-start<=timedelta(hours=8):
            return REVIEW
    return kind,start.astimezone(LOCAL),end.astimezone(LOCAL),""

def extract(api,msg,subject):
    payload=msg["payload"]
    received=datetime.fromtimestamp(int(msg["internalDate"])/1000,LOCAL)
    if CHANGE.search(subject) or re.match(r"^(?:re|fw|fwd):",subject,re.I):
        return REVIEW if MEET.search(subject) or DUE.search(subject) else "No schedule"
    files=[p for p in parts(payload) if p.get("mimeType")=="text/calendar" or p.get("filename","").lower().endswith(".ics")]
    if files:
        part=files[0]
        if len(files)>1 or part["body"].get("size",0)>250000:
            return REVIEW
        if "attachmentId" in part["body"]:
            from urllib.parse import quote
            path=MAIL+"messages/"+quote(msg["id"],safe="")+"/attachments/"+quote(part["body"]["attachmentId"],safe="")
            part={"body":api.api("GET",path)}
        return invitation(decoded(part)) or REVIEW
    body=plain(payload)
    if not body.strip():
        for p in parts(payload):
            if p.get("mimeType")=="text/html" and not p.get("filename"):
                parser=Visible()
                parser.feed(decoded(p)[:180000].decode("utf8","replace"))
                body=" ".join(parser.words)
                break
    result=parse_text(subject,body,received)
    if result==REVIEW and not (MEET.search(subject) or DUE.search(subject) or DAY.search(body) or CHANGE.search(subject)):
        return "No schedule"
    return result

def key(value):
    return hashlib.sha256(value.encode()).hexdigest()

def plan(api,msg,subject,slot,now):
    kind,start,end,uid=slot
    timed=isinstance(start,datetime)
    at=start if timed else datetime.combine(start,time(),LOCAL)
    until=end if timed else datetime.combine(end,time(),LOCAL)
    if (timed and start<=now) or until<=now:
        return "Past"
    if at>now+timedelta(days=365):
        return REVIEW
    if uid and api.api("GET",EVENTS,{"iCalUID":uid,"maxResults":1}).get("items"):
        return "Already on calendar"
    title=re.sub(r"^(?:(?:invitation|reminder|deadline|meeting)\s*:\s*)+","",subject,flags=re.I)[:145]
    if not title or re.search(r"\b(?:otp|password|verification code|passcode)\b",title,re.I):
        return REVIEW
    title=re.sub(r"https?://\S+","",title)
    ident=key(kind+str(start)+title.casefold())
    busy=api.interval(at,until)
    for e in busy:
        old=e.get("summary","").casefold()
        if e["id"]==ident or (title.casefold() in old or (old and old in title.casefold())):
            return "Already on calendar"
    if kind=="Meeting" and any(e.get("transparency")!="transparent" for e in busy):
        return "Conflict - review"
    field="dateTime" if timed else "date"
    offsets=[30,10] if kind=="Meeting" else [1440,120,15] if timed else [1440,720]
    data={"id":ident,"summary":kind+": "+title,"visibility":"private",
          "transparency":"opaque" if kind=="Meeting" else "transparent",
          "start":{field:start.isoformat()},"end":{field:end.isoformat()},
          "extendedProperties":{"private":{"orionMail":msg["id"],"orionKind":kind}},
          "reminders":{"useDefault":False,"overrides":[{"method":"popup","minutes":m} for m in offsets]}}
    return data

def scan(api,preview=False,limit=20,store=None,enabled=lambda:True):
    owner=key(api.profile().casefold())
    path=store or STORE.with_name("schedule.sqlite")
    now=datetime.now(LOCAL)
    report=[]
    with closing(sqlite3.connect(path,timeout=10)) as db:
        db.execute("CREATE TABLE IF NOT EXISTS history(owner TEXT,mid TEXT,stamp TEXT,status TEXT,PRIMARY KEY(owner,mid))")
        ids={r[0] for r in db.execute("SELECT mid FROM history WHERE owner=?",(owner,))}
        refs=[]
        params={"q":QUERY,"maxResults":500}
        for _ in range(5):
            page=api.api("GET",MAIL+"messages",params)
            refs.extend(r["id"] for r in page.get("messages",[]) if r["id"] not in ids)
            if not page.get("nextPageToken") or len(refs)>=limit:
                break
            params["pageToken"]=page["nextPageToken"]
        for mid in refs[:limit]:
            if not enabled():
                break
            try:
                msg=api.api("GET",MAIL+"messages/"+mid,{"format":"full"})
            except Notice as exc:
                if "Item unavailable" in str(exc):
                    continue
                raise
            labels=set(msg.get("labelIds",[]))
            if "INBOX" not in labels or labels.intersection({"SPAM","TRASH","SENT","DRAFT"}):
                continue
            subject=next((clean(h["value"]) for h in msg["payload"]["headers"] if h["name"].lower()=="subject"),"")
            try:
                slot=extract(api,msg,subject)
            except (KeyError,TypeError,ValueError,OverflowError,AttributeError,IndexError):
                slot=REVIEW
            if isinstance(slot,tuple) and labels.intersection({"CATEGORY_PROMOTIONS","CATEGORY_SOCIAL"}) and not labels.intersection({"IMPORTANT","STARRED"}):
                slot=REVIEW
            if slot==REVIEW and "CATEGORY_PROMOTIONS" in labels and not labels.intersection({"IMPORTANT","STARRED"}):
                slot="No schedule"
            result=plan(api,msg,subject,slot,now) if isinstance(slot,tuple) else slot
            if isinstance(result,dict):
                result_kind=slot[0]
                if preview:
                    result="Would add "+result_kind
                else:
                    if not enabled():
                        break
                    try:
                        api.api("POST",EVENTS,{"sendUpdates":"none"},result)
                        result="Added "+result_kind
                    except Notice as exc:
                        if "409" not in str(exc):
                            raise
                        result="Already on calendar"
            report.append((mid,result))
            if not preview:
                with db:
                    db.execute("INSERT OR IGNORE INTO history VALUES(?,?,?,?)",(owner,mid,now.isoformat(),result))
        counts=dict(db.execute("SELECT status,count(*) FROM history WHERE owner=? AND stamp>=? GROUP BY status",
                               (owner,(now-timedelta(days=30)).isoformat())))
        review=[r[0] for r in db.execute("SELECT mid FROM history WHERE owner=? AND status IN (?,?) AND stamp>=? ORDER BY stamp DESC LIMIT 25",
                                      (owner,REVIEW,"Conflict - review",(now-timedelta(days=30)).isoformat()))]
    return report,counts,review
