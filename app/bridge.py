import hashlib
import sys, json, time, secrets, threading, http.client, ctypes, shutil, os
from pathlib import Path
from http.cookies import SimpleCookie
HERE=Path(__file__).resolve().parent
BUDDY=HERE.parent
sys.path[:0]=[str(HERE/"lib"),str(BUDDY)]
from core.organizer import Organizer
from core.local import MODEL
from core.automation import NVIDIA
from waitress import create_server
from intent import route

def ollama(path,body=None):
    c=http.client.HTTPConnection("127.0.0.1",11434,timeout=90 if body else 2)
    try:
        c.request("POST" if body else "GET",path,json.dumps(body) if body else None,{"Content-Type":"application/json"})
        r=c.getresponse()
        if r.status!=200: raise OSError()
        return json.loads(r.read(1000000))
    finally:c.close()

def battery():
    b=(ctypes.c_ubyte*12)()
    if ctypes.windll.kernel32.GetSystemPowerStatus(b) and b[2]<=100:return b[2]
    return None

LIFE=180*86400
COOKIE="; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age="+str(LIFE)

def digest(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()

class Bridge:
    def __init__(self,host,org=None,storage=None):
        self.host=host
        self.org=org or Organizer()
        self.lock=threading.RLock()
        self.inference=threading.Lock()
        self.file=(Path(storage) if storage else Path(os.environ["LOCALAPPDATA"])/"ORIONConnect")/"phone.json"
        self.ticket=self.session=None
        self.until=self.expiry=0
        try:
            saved=json.loads(self.file.read_text(encoding="ascii"))
            expiry=int(saved["expiry"])
            key=saved["hash"]
            if saved["host"]==host and isinstance(key,str) and len(key)==64 and time.time()<expiry<=time.time()+LIFE:
                self.session,self.expiry=key,expiry
        except (OSError,ValueError,KeyError,TypeError,OverflowError):
            pass
    def remember(self,key):
        expiry=int(time.time())+LIFE
        self.file.parent.mkdir(parents=True,exist_ok=True)
        tmp=self.file.with_suffix(".new")
        tmp.write_text(json.dumps(dict(host=self.host,expiry=expiry,hash=key)),encoding="ascii")
        os.replace(tmp,self.file)
        self.session,self.expiry=key,expiry
    def revoke(self):
        with self.lock:
            self.file.unlink(missing_ok=True)
            self.ticket=self.session=None
            self.until=self.expiry=0
    def issue(self):
        with self.lock:
            self.revoke()
            self.ticket=secrets.token_urlsafe(32)
            self.until=time.monotonic()+180
            return self.ticket
    def __call__(self,e,send):
        def reply(status,data,headers=[],mime="application/json"):
            send(status,[("Content-Type",mime),("Cache-Control","no-store"),("Referrer-Policy","no-referrer"),("X-Content-Type-Options","nosniff"),("Content-Security-Policy","default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")]+headers)
            return [data if isinstance(data,bytes) else json.dumps(data).encode()]
        def deny():return reply("403 Forbidden",{"error":"Pair from the laptop to continue."})
        if e.get("HTTP_HOST")!=self.host:return deny()
        path=e["PATH_INFO"]
        if e["REQUEST_METHOD"]=="GET" and path in ("/","/app.js","/style.css","/manifest.webmanifest","/icon.png"):
            file=HERE/(path[1:] or "index.html")
            return reply("200 OK",file.read_bytes(),mime={".js":"text/javascript",".html":"text/html; charset=utf-8",".css":"text/css",".webmanifest":"application/manifest+json",".png":"image/png"}[file.suffix])
        if e["REQUEST_METHOD"]!="POST" or e.get("HTTP_ORIGIN")!="https://"+self.host or e.get("CONTENT_TYPE")!="application/json":return deny()
        try:
            n=int(e.get("CONTENT_LENGTH") or 0)
            if not 0<n<=32768:return deny()
            obj=json.loads(e["wsgi.input"].read(n))
            if not isinstance(obj,dict):return deny()
            with self.lock:
                now=time.monotonic()
                if path=="/pair":
                    if not self.ticket or now>=self.until or not secrets.compare_digest(str(obj.get("ticket","")),self.ticket):return deny()
                    self.ticket=None
                    token=secrets.token_urlsafe(32)
                    self.remember(digest(token))
                    return reply("200 OK",{},[("Set-Cookie","__Host-orion="+token+COOKIE)])
                cookie=SimpleCookie(e.get("HTTP_COOKIE","")).get("__Host-orion")
                if not cookie or not self.session or time.time()>=self.expiry or not secrets.compare_digest(digest(cookie.value),self.session):return deny()
                if path=="/logout":
                    self.revoke()
                    return reply("200 OK",{},[("Set-Cookie","__Host-orion=; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=0")])
                body=str(obj.get("text","")).strip()
                if path in ("/task","/note") and 0<len(body)<=500:
                    self.org.add(path[1:],body)
                    return reply("200 OK",{"ok":True})
                if path=="/state":
                    if self.expiry-time.time()<=LIFE-3600:
                        self.remember(self.session)
                    return reply("200 OK",{"battery":battery(),"free":shutil.disk_usage(BUDDY).free//2**30, "tasks":[s for _,s in self.org.entries("task")[:25]],"notes":[s for _,s in self.org.entries("note")[:15]]},[("Set-Cookie","__Host-orion="+cookie.value+COOKIE)])
                session=self.session
            if path=="/ask" and 0<len(body)<=1500 and obj.get("model") in ("Auto","Gemma","Nemotron"):
                selected=obj["model"]
                if selected=="Auto":
                    try:kind=route(body)
                    except (ValueError,OSError,KeyError):kind="chat"
                    with self.lock:
                        if session!=self.session or time.time()>=self.expiry:return deny()
                        answer=None
                        if kind=="battery":
                            level=battery()
                            answer=f"Your laptop battery is at {level}%." if level is not None else "Battery status is unavailable."
                        elif kind=="storage":
                            free=shutil.disk_usage(BUDDY).free/2**30
                            answer=f"Your laptop has {free:.1f} GiB free on the ORION drive."
                        elif kind in ("tasks","notes"):
                            rows=self.org.entries(kind[:-1])
                            title="Open tasks" if kind=="tasks" else "Saved notes"
                            answer=f"{title} ({len(rows)})"+("\n"+"\n".join("• "+entry[:500] for _,entry in rows[:10]) if rows else "")
                            if len(rows)>10:answer+="\nShowing the 10 most recent."
                        if answer is not None:
                            return reply("200 OK",{"answer":answer,"source":"ORION local"})
                    selected="Nemotron" if kind=="code" else "Gemma"
                history=obj.get("history",[])
                if not isinstance(history,list):return deny()
                messages=[{"role":"system","content":"You are ORION on a phone. Give concise answers. Chat only. Never claim to perform actions, access files, or know laptop status."}]
                for pair in history[-3:]:
                    if isinstance(pair,list) and len(pair)==2 and all(isinstance(t,str) for t in pair):
                        messages.extend([{"role":"user","content":pair[0][:400]},{"role":"assistant","content":pair[1][:700]}])
                messages.append({"role":"user","content":body})
                if not self.inference.acquire(False):return reply("409 Conflict",{"error":"The laptop is answering another question."})
                try:
                    data=ollama("/api/chat",{"model":MODEL if selected=="Gemma" else NVIDIA,"stream":False,"think":False,"options":{"num_predict":350},"messages":messages})
                    if session!=self.session or time.time()>=self.expiry:return deny()
                    return reply("200 OK",{"source":selected,"answer":data["message"]["content"] or "No answer returned."})
                finally:self.inference.release()
            return reply("400 Bad Request",{"error":"Unsupported action or invalid length."})
        except Exception:
            return reply("503 Service Unavailable",{"error":"Local model unavailable or timed out." if path=="/ask" else "Could not complete the request. Refresh before retrying."})

