"""Fixed recipient WhatsApp notifications. No model tools or general send API."""
import json,os,re
from pathlib import Path
from datetime import datetime,timedelta
from contextlib import closing
from core.store import load
from core.alerts import db
import requests

FILE=Path(os.environ["LOCALAPPDATA"])/"ORION"/"alerts.dpapi"

def validate(cfg):
    for name,pattern in {"sid":"AC[0-9a-fA-F]{32}","token":"[0-9a-fA-F]{32}",
                         "template":"HX[0-9a-fA-F]{32}","sender":r"\+[1-9]\d{7,14}","recipient":r"\+[1-9]\d{7,14}"}.items():
        if not re.fullmatch(pattern,cfg[name],re.ASCII):
            raise ValueError("Check "+name+". Use international numbers with + and country code.")
    if cfg["sender"]==cfg["recipient"]:
        raise ValueError("The sender must be separate from your own WhatsApp number.")

def store(cfg):
    import win32crypt
    validate(cfg)
    FILE.parent.mkdir(parents=True,exist_ok=True)
    tmp=FILE.with_suffix(".tmp")
    tmp.write_bytes(win32crypt.CryptProtectData(json.dumps(cfg).encode(),"ORION WhatsApp",None,None,None,1))
    tmp.replace(FILE)

def read():
    import win32crypt
    cfg=json.loads(win32crypt.CryptUnprotectData(FILE.read_bytes(),None,None,None,1)[1])
    validate(cfg)
    return cfg

def trial_test(cfg,connect_trial=False):
    validate(cfg)
    base="https://api.twilio.com/2010-04-01/Accounts/"+cfg["sid"]
    opts=dict(auth=(cfg["sid"],cfg["token"]),timeout=(4,10),allow_redirects=False)
    account=requests.get(base+".json",**opts)
    if account.status_code!=200:
        return "Account check failed. Nothing sent."
    info=account.json()
    if info.get("sid")!=cfg["sid"] or info.get("type")!="Trial" or info.get("status")!="active":
        return "Free trial not confirmed. Nothing sent."
    if connect_trial:
        target="whatsapp:"+cfg["recipient"]
        sender="whatsapp:"+cfg["sender"]
        r=requests.get(base+"/Messages.json",params={"From":sender,"To":target,"PageSize":5},**opts)
        if r.status_code!=200:
            return "Unable to check Twilio message history. Nothing saved."
        for row in r.json().get("messages",[]):
            status=row.get("status")
            if row.get("from")==sender and row.get("to")==target and status in ("sent","delivered","read"):
                store(cfg)
                return "Connected to the trial. Last WhatsApp status: "+status+"."
        return "No matching sent trial message. Check both numbers and try again."
    payload={"To":"whatsapp:"+cfg["recipient"],"From":"whatsapp:"+cfg["sender"],"ContentSid":cfg["template"]}
    r=requests.post(base+"/Messages.json",data=payload,**opts)
    if r.status_code!=201:
        return "Twilio rejected the test ("+str(r.status_code)+"). Check your sandbox."
    return "Test submitted. Check WhatsApp for delivery."

def post(cfg,summary,ref):
    return "Automatic WhatsApp disabled in trial mode"

def flush():
    if not load("settings.json",{}).get("whatsapp_alerts",False):
        return
    now=datetime.now()
    with closing(db()) as c:
        with c:
            c.execute("UPDATE alerts SET status='Expired' WHERE status='Pending' AND created<?",((now-timedelta(minutes=15)).isoformat(),))
            c.execute("UPDATE alerts SET status='Unconfirmed' WHERE status='Sending' AND created<?",((now-timedelta(minutes=2)).isoformat(),))
        for key,summary in c.execute("SELECT id,summary FROM alerts WHERE status='Pending' ORDER BY created LIMIT 5").fetchall():
            if not load("settings.json",{}).get("whatsapp_alerts",False):
                return
            with c:
                if not c.execute("UPDATE alerts SET status='Sending' WHERE id=? AND status='Pending'",(key,)).rowcount:
                    continue
            try:
                status=post(read(),summary,key[:8].upper())
            except Exception:
                status="Unconfirmed. Check Twilio."
            with c:
                c.execute("UPDATE alerts SET status=? WHERE id=?",(status,key))

