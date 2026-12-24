"""Per-user Windows scheduled job. No interactive desktop access or cloud generation."""
from datetime import datetime,timedelta
import sqlite3
from contextlib import closing
from uuid import uuid4
from PySide6.QtCore import QLockFile
from core.store import DATA,load,save

def enabled():
    return load("settings.json",{}).get("background_enabled",True)

def process_local(folder=DATA):
    dbfile=folder/"tasks.sqlite"
    if not dbfile.exists():
        return "No queue"
    with closing(sqlite3.connect(dbfile,timeout=5)) as db:
        db.row_factory=sqlite3.Row
        with db:
            db.execute("UPDATE tasks SET state='Interrupted' WHERE state='Background'")
            task=db.execute("SELECT * FROM tasks WHERE state='Waiting' AND kind IN (3,4,5) AND due<=? ORDER BY due,id LIMIT 1",(datetime.now().isoformat(),)).fetchone()
            if not task or not enabled():
                return "No due local work"
            if not db.execute("UPDATE tasks SET state='Background' WHERE id=? AND state='Waiting'",(task["id"],)).rowcount:
                return "Already running"
        due=datetime.fromisoformat(task["due"])
        try:
            from ui.tasks import execute
            content=execute(dict(task))
            target=folder/"results"/f"task-{task['id']}-{datetime.now():%Y%m%d-%H%M%S}-{uuid4().hex[:6]}.md"
            target.parent.mkdir(exist_ok=True)
            with target.open("x",encoding="utf8") as f:
                f.write(content)
            report=f"{target}\n\n{content[:12000]}"
            state="Done"
            if task["days"]:
                state="Waiting"
                while due<=datetime.now():
                    due+=timedelta(days=task["days"])
        except Exception as exc:
            state,report="Failed",type(exc).__name__+". Check the local model or folder and retry."
        with db:
            db.execute("UPDATE tasks SET state=?,report=?,due=? WHERE id=? AND state='Background'",(state,report,due.isoformat(),task["id"]))
        return "Local task "+state

def main():
    if not enabled():
        return
    lock=QLockFile(str(DATA/"automation.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        return
    try:
        app=QLockFile(str(DATA/"buddy.lock"))
        app.setStaleLockTime(0)
        if not app.tryLock(0):
            return
        app.unlock()
        from core import evening
        if evening.launch_if_due():
            return
        report=[]
        from core.google_link import STORE,restore
        from core import alerts,phone
        try:
            alerts.reminders(load("reminders.json",[]))
            if STORE.exists() and load("settings.json",{}).get("google_monitor",True):
                notices=alerts.collect(restore())
                report.append(f"{len(notices)} notification updates.")
        except Exception:
            report.append("Alert check interrupted.")
        if enabled():
            phone.flush()
        if STORE.exists() and load("settings.json",{}).get("auto_schedule",True):
            try:
                from core.mail_schedule import scan
                rows,_,_=scan(restore(),enabled=lambda:enabled() and STORE.exists() and load("settings.json",{}).get("auto_schedule",True))
                report.append(f"Checked {len(rows)} new candidates. Added {sum(v.startswith('Added') for _,v in rows)} events.")
            except Exception as exc:
                report.append("Google check failed ("+type(exc).__name__+"). Open Google in ORION.")
        if enabled():
            report.append(process_local())
        save("automation_status.json",{"time":datetime.now().strftime("%d %b %H:%M"),"result":" ".join(report)})
    finally:
        lock.unlock()

if __name__=="__main__":
    main()
