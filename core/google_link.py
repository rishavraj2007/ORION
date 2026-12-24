"""Direct user-authorized Google access. No message or calendar content is passed to the chat model."""
import base64
import json
import os
import re
import uuid
from datetime import datetime, timedelta
from email.message import EmailMessage
from email.policy import SMTP
from pathlib import Path
from urllib.parse import quote

SCOPES = ["https://www.googleapis.com/auth/gmail.modify",
          "https://www.googleapis.com/auth/calendar.events.owned"]
MAIL = "https://gmail.googleapis.com/gmail/v1/users/me/"
EVENTS = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
STORE = Path(os.environ["LOCALAPPDATA"])/"ORION"/"google.dpapi"


class Notice(Exception):
    pass


def seal(credentials):
    import win32crypt
    STORE.parent.mkdir(parents=True,exist_ok=True)
    blob = win32crypt.CryptProtectData(credentials.to_json().encode(),"ORION Google",None,None,None,1)
    temp = STORE.with_suffix("."+uuid.uuid4().hex+".new")
    temp.write_bytes(blob)
    temp.replace(STORE)


def authorize(filename):
    from google_auth_oauthlib.flow import InstalledAppFlow
    info = json.loads(Path(filename).read_text("utf-8-sig")).get("installed",{})
    if (info.get("auth_uri")!="https://accounts.google.com/o/oauth2/auth" or
        info.get("token_uri")!="https://oauth2.googleapis.com/token" or
        not info.get("client_id","").endswith(".apps.googleusercontent.com") or
        not info.get("client_secret")):
        raise Notice("Choose a Google OAuth Desktop app JSON downloaded from Google Cloud.")
    flow = InstalledAppFlow.from_client_config({"installed":info},SCOPES,autogenerate_code_verifier=True)
    flow.run_local_server(host="127.0.0.1",port=0,timeout_seconds=180,access_type="offline",
        prompt="select_account consent",authorization_prompt_message=None,
        success_message="Google sign-in returned to ORION. Close this tab and check the connection in ORION.")
    cred = flow.credentials
    if not cred.refresh_token or not set(SCOPES).issubset(cred.granted_scopes or cred.scopes or []):
        raise Notice("Both Gmail and Calendar permissions are needed. Connect again.")
    account = Google(cred)
    profile = account.profile()
    account.events(1)
    seal(cred)
    return profile


def restore():
    if not STORE.exists():
        raise Notice("Connect Google first.")
    import win32crypt
    from google.oauth2.credentials import Credentials
    raw = win32crypt.CryptUnprotectData(STORE.read_bytes(),None,None,None,1)[1]
    info = json.loads(raw)
    if info.get("token_uri")!="https://oauth2.googleapis.com/token":
        raise Notice("Reconnect Google.")
    return Google(Credentials.from_authorized_user_info(info,SCOPES))


def clean(value):
    return " ".join(re.sub(r"[\u202a-\u202e\u2066-\u2069]","",str(value)).split())


def plain(payload):
    if payload.get("filename"):
        return ""
    if payload.get("mimeType")=="text/plain":
        data = payload.get("body",{}).get("data","")
        return base64.urlsafe_b64decode(data+"===")[:45000].decode("utf8","replace")
    return "\n".join(filter(None,(plain(p) for p in payload.get("parts",[]))))[:45000]


def when(event):
    start=event.get("start",{})
    return datetime.fromisoformat(start["dateTime"]).astimezone().strftime("%a %d %b %H:%M") if "dateTime" in start else start.get("date","")+" all day"


def editable(event):
    return (not event.get("attendees") and not event.get("attendeesOmitted") and
            event.get("organizer",{}).get("self") is True and
            not event.get("recurringEventId") and not event.get("recurrence") and
            event.get("eventType","default")=="default" and "dateTime" in event.get("start",{}))


def schedule_command(text):
    match=re.fullmatch(r"schedule (.+?) (today|tomorrow|\d{4}-\d\d-\d\d) at (\d{1,2})(?::(\d\d))?\s*(am|pm)?(?: for (\d+) (minutes?|hours?))?[.!]?",text,re.I)
    if not match:
        return None
    name,day,h,m,period,length,unit=match.groups()
    d=datetime.now()
    if day.lower()=="tomorrow":
        d+=timedelta(days=1)
    elif day.lower()!="today":
        d=datetime.fromisoformat(day)
    h=int(h)
    if period:
        if not 1<=h<=12:
            raise ValueError
        h=h%12+12*(period.lower()=="pm")
    elif h<13 and not m:
        raise ValueError
    return name,d.replace(hour=h,minute=int(m or 0),second=0,microsecond=0),int(length or 60)*(60 if (unit or "").lower().startswith("hour") else 1)


class Google:
    def __init__(self,cred):
        self.cred=cred

    def api(self,method,url,params=None,body=None,etag=None):
        from google.auth.transport.requests import Request
        import requests
        if not self.cred.valid:
            self.cred.refresh(Request())
            seal(self.cred)
        headers={"Authorization":"Bearer "+self.cred.token}
        if etag:
            headers["If-Match"]=etag
        response=requests.request(method,url,params=params,json=body,headers=headers,timeout=(6,22),allow_redirects=False)
        if not 200<=response.status_code<300:
            msg={401:"Reconnect Google.",403:"Enable both APIs and grant both permissions.",404:"Item unavailable. Refresh.",
                 412:"The event changed. Refresh before trying again.",429:"Google rate limit. Try later."}
            raise Notice(msg.get(response.status_code,f"Google returned {response.status_code}. Check Google before retrying."))
        return response.json() if response.content else {}

    def profile(self):
        return self.api("GET",MAIL+"profile")["emailAddress"]

    def inbox(self,query="in:inbox",limit=12):
        result=self.api("GET",MAIL+"messages",{"maxResults":limit,"q":query})
        return [self.metadata(ref["id"]) for ref in result.get("messages",[])]

    def metadata(self,mid):
        row=self.api("GET",MAIL+"messages/"+quote(mid,safe=""),
                     {"format":"metadata","metadataHeaders":["From","Subject","Date"]})
        headers={v["name"].lower():clean(v["value"]) for v in row["payload"].get("headers",[])}
        return dict(id=row["id"],subject=headers.get("subject","(no subject)"),
                         sender=headers.get("from",""),date=headers.get("date",""),labels=row.get("labelIds",[]))

    def body(self,row):
        data=self.api("GET",MAIL+"messages/"+quote(row["id"],safe=""),{"format":"full"})
        return plain(data["payload"]) or "Preview only\n"+data.get("snippet","")

    def label(self,row,add=(),remove=()):
        allowed={"INBOX","UNREAD","STARRED"}
        if not set(add).union(remove)<=allowed:
            raise Notice("Unsupported label.")
        self.api("POST",MAIL+"messages/"+quote(row["id"],safe="")+"/modify",
                 body={"addLabelIds":list(add),"removeLabelIds":list(remove)})

    def trash(self,row,approved=False):
        if approved is not True:
            raise Notice("Approval required.")
        self.api("POST",MAIL+"messages/"+quote(row["id"],safe="")+"/trash")

    def compose(self,to,subject,text,send=False,approved=False):
        if not re.fullmatch(r"[A-Za-z0-9._%+~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",to) or not text.strip():
            raise Notice("Enter one email address and a message.")
        if send and approved is not True:
            raise Notice("Send requires approval.")
        msg=EmailMessage(policy=SMTP)
        msg["To"],msg["Subject"]=to,subject
        msg.set_content(text)
        obj={"raw":base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")}
        self.api("POST",MAIL+("messages/send" if send else "drafts"),body=obj if send else {"message":obj})

    def interval(self,start,end):
        params={"timeMin":start.astimezone().isoformat(),"timeMax":end.astimezone().isoformat(),
                "singleEvents":"true","orderBy":"startTime","maxResults":100,"showDeleted":"false"}
        result=self.api("GET",EVENTS,params)
        if result.get("nextPageToken"):
            raise Notice("Too many events. Select a shorter time range.")
        return result.get("items",[])

    def events(self,days=7):
        start=datetime.now().replace(hour=0,minute=0,second=0,microsecond=0)
        return self.interval(start,start+timedelta(days=days))

    def event(self,title,start,minutes,existing=None):
        if not title.strip() or not 1<=minutes<=1440 or start.astimezone()<=datetime.now().astimezone():
            raise Notice("Choose a title, a future start and a duration of 1 to 1440 minutes.")
        if existing and not editable(existing):
            raise Notice("Only your own one-time events without guests can be changed here.")
        end=start+timedelta(minutes=minutes)
        if any(e.get("transparency")!="transparent" and e["id"]!=(existing or {}).get("id") for e in self.interval(start,end)):
            raise Notice("That time overlaps a busy event. Choose a free time.")
        data={"summary":title.strip(),"start":{"dateTime":start.astimezone().isoformat()},
              "end":{"dateTime":end.astimezone().isoformat()}}
        if existing:
            return self.api("PATCH",EVENTS+"/"+quote(existing["id"],safe=""),body=data,etag=existing["etag"])
        data.update({"id":uuid.uuid4().hex,"visibility":"private","reminders":{"useDefault":False,"overrides":[{"method":"popup","minutes":10}]}})
        return self.api("POST",EVENTS,body=data)

    def delete_event(self,event,approved=False):
        if approved is not True or not editable(event):
            raise Notice("Approval and a personal, non-recurring event are required.")
        self.api("DELETE",EVENTS+"/"+quote(event["id"],safe=""),etag=event["etag"])

    def poll(self):
        unread=self.api("GET",MAIL+"labels/INBOX").get("messagesUnread",0)
        now=datetime.now()
        due=[e for e in self.interval(now,now+timedelta(minutes=16))
             if "dateTime" in e["start"] and datetime.fromisoformat(e["start"]["dateTime"])>now.astimezone()]
        return unread,due
