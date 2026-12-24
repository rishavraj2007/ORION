"""ORION alerts. Only locally constructed summaries may leave the device."""
import hashlib
import sqlite3
from datetime import datetime,timedelta
from contextlib import closing
from core.store import DATA,load

def db():
    DATA.mkdir(exist_ok=True,parents=True)
    conn=sqlite3.connect(DATA/"alerts.sqlite",timeout=4)
    conn.execute("CREATE TABLE IF NOT EXISTS alerts(id TEXT PRIMARY KEY, created TEXT, kind TEXT, summary TEXT, status TEXT)")
    return conn

def history():
    with closing(db()) as c:
        return c.execute("SELECT created,summary,status FROM alerts WHERE status!='Grouped' ORDER BY rowid DESC LIMIT 50").fetchall()

def record(kind,items,now,expired=False):
    # Claim each event once across scheduler and window, even after a restart.
    with closing(db()) as c, c:
        c.execute("DELETE FROM alerts WHERE created<?",((now-timedelta(days=30)).isoformat(),))
        fresh=[]
        for key,stamp in items:
            digest=hashlib.sha256((kind+key).encode()).hexdigest()
            if c.execute("SELECT 1 FROM alerts WHERE id=?",(digest,)).fetchone() or digest in [x[0] for x in fresh]:
                continue
            fresh.append((digest,stamp))
        if not fresh:
            return
        count=len(fresh)
        if kind=="mail":
            summary=f"{count} new important unread email"+("s" if count!=1 else "")+". Check Gmail."
        elif kind=="reminder":
            summary=f"{count} personal reminder"+("s" if count!=1 else "")+" due. Check ORION."
        elif kind in ("meeting","deadline"):
            noun="Meeting" if kind=="meeting" else "Deadline"
            summary=(noun if count==1 else f"{count} {noun.lower()}s, next")+" at "+min(t for _,t in fresh).strftime("%H:%M")+". Check Calendar."
        else:
            raise ValueError("Unknown alert")
        status="Local only"
        if not expired and load("settings.json",{}).get("whatsapp_alerts",False):
            status="Pending"
        for i,(digest,_) in enumerate(fresh):
            c.execute("INSERT INTO alerts VALUES(?,?,?,?,?)",(digest,now.isoformat(),kind,summary,status if not i else "Grouped"))
    return summary

def collect(api,now=None):
    from core.google_link import MAIL
    now=now or datetime.now()
    updates=[]
    groups={"meeting":[],"deadline":[]}
    try:
        for e in api.interval(now,now+timedelta(hours=2)):
            if e.get("status")=="cancelled" or e.get("eventType","default")!="default":
                continue
            if any(x.get("self") and x.get("responseStatus")=="declined" for x in e.get("attendees",[])):
                continue
            start=e.get("start",{}).get("dateTime")
            if not start:
                continue
            stamp=datetime.fromisoformat(start).astimezone().replace(tzinfo=None)
            kind=e.get("extendedProperties",{}).get("private",{}).get("orionKind","")
            title=e.get("summary","").casefold()
            deadline=kind=="Deadline" or any(x in title for x in ("deadline","due date","submission","due:"))
            if not deadline and not (kind=="Meeting" or e.get("attendees") or e.get("conferenceData") or any(x in title for x in ("meeting","interview","appointment","standup","stand-up","call","class"))):
                continue
            if now<stamp<=now+timedelta(minutes=120 if deadline else 16):
                groups["deadline" if deadline else "meeting"].append((e["id"]+start,stamp))
        for kind,items in groups.items():
            if items:
                updates.append(record(kind,items,now))
    except Exception:
        updates.append("Calendar alerts unavailable. Check Google in ORION.")
    try:
        since=int((now-timedelta(minutes=30)).timestamp())
        rows=api.api("GET",MAIL+"messages",{"maxResults":50,"q":f"in:inbox is:unread is:important after:{since} -category:promotions -category:social"})
        ids=[(m["id"],now) for m in rows.get("messages",[])]
        if ids:
            updates.append(record("mail",ids,now))
    except Exception:
        updates.append("Important mail alerts unavailable. Check Google in ORION.")
    return [x for x in updates if x]

def reminders(rows,now=None):
    now=now or datetime.now()
    items=[]
    for row in rows:
        stamp=datetime.fromisoformat(row["due"])
        if now-timedelta(minutes=15)<stamp<=now:
            items.append((row["due"]+row["text"],stamp))
    return record("reminder",items,now) if items else None

