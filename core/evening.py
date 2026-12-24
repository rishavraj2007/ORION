"""Evening mail scheduling. Persist only the completed time window."""
import ctypes
from datetime import datetime
from core.store import load,save

STATE="evening_mail.json"

def unlocked():
    from ctypes import wintypes as wt
    u=ctypes.WinDLL("user32")
    u.OpenInputDesktop.restype=wt.HANDLE
    desk=u.OpenInputDesktop(0,False,1)
    if not desk:
        return False
    try:
        name=ctypes.create_unicode_buffer(128)
        used=wt.DWORD()
        return bool(u.GetUserObjectInformationW(wt.HANDLE(desk),2,name,ctypes.sizeof(name),ctypes.byref(used)) and name.value.casefold()=="default")
    finally:
        u.CloseDesktop(wt.HANDLE(desk))

def due(now):
    if now.hour<19 or not load("settings.json",{}).get("evening_mail",False):
        return False
    return load(STATE,{}).get("day")!=now.date().isoformat() and unlocked()

def prepare(now):
    from core import daily_mail,google_link
    end=int(now.timestamp())
    start=load(STATE,{}).get("end")
    if not isinstance(start,int) or start>=end:
        start=int(now.replace(hour=0,minute=0,second=0,microsecond=0).timestamp())
    text=daily_mail.summary(google_link.restore(),now,window=(start,end))
    return {"day":now.date().isoformat(),"end":end},text

def deliver(window,now):
    state,text=window.mail_ready
    if state["day"]!=now.date().isoformat() or not due(now):
        return
    window.mail_ready=None
    window.stop_speaking()
    if window.voice:
        window.voice.hold.set()
    window.busy=True
    window.fresh=False
    window.private_plan=True
    window.you.setText("Evening Gmail summary")
    window.source.setText("Gmail  /  Summarized locally")
    window.answer(text,text)
    save(STATE,state)
    window.mail_done=state["day"]

def launch_if_due():
    from core import google_link
    import subprocess,sys
    from core.store import ROOT
    if google_link.STORE.exists() and due(datetime.now()):
        subprocess.Popen([sys.executable,str(ROOT/"buddy.py"),"--small"],cwd=ROOT,
                         creationflags=subprocess.CREATE_NO_WINDOW)
        return True
    return False
