"""Read-only Gmail voice shortcuts. Never pass message text to tools or chat."""
import hashlib,re
from contextlib import closing
from datetime import datetime,timedelta
from email.utils import parseaddr
from core import alerts,google_link as google
from core.commands import tidy

def request(text):
    q=tidy(text).replace("e-mail","email").replace("e mail","email")
    q=re.sub(r"\b(?:g mail|google mail)\b","gmail",q)
    q=re.sub(r"\bun[ -]read\b","unread",q)
    q=re.sub(r"^(?:can you |could you |please |mate )+","",q)
    q=re.sub(r"^read (?:out |me |aloud )+","read ",q)
    q=re.sub(r" (?:please|mate|for me|out loud|aloud)$","",q)
    q=re.sub(r"^please ","",q)
    q=re.sub(r" (?:in|on|from) (?:my )?gmail$","",q) if re.search(r"\b(?:emails?|mails?)\b",q) else q
    from core import daily_mail
    if daily_mail.matches(q):
        return ("digest",None,False,False)
    if re.fullmatch(r"read (?:my |the )?(?:gmail|inbox|emails|mails)",q):
        q="read my latest emails"
    if re.fullmatch(r"read (?:my |the )?(?:email|mail)",q):
        q="read my latest email"
    if not re.search(r"\b(?:emails?|mails?|gmail|inbox)\b",q):
        return
    if not re.match(r"^(?:tell me|read|summari[sz]e|what|who|explain|give me|describe|show me|check|which|any new|did i get)\b",q):
        return
    if re.search(r"\b(?:send|delete|reply|forward|archive|trash|compose|draft|write|mark|screen)\b",q):
        return
    if not re.search(r"\b(?:that|this|latest|last|recent|new|just|notification|notified|alert|received|unread|important|first|second|third|fourth|fifth|my|the email|the mail)\b",q):
        return
    if not re.search(r"\b(?:that|this|latest|last|recent|new|just|notification|notified|alert|received|unread|important|first|second|third|fourth|fifth)\b",q) and not re.match(r"^(read|summari[sz]e|tell me about|explain|what's in|what is in|what does|what did|who sent)",q):
        return
    if re.search(r"\b(?:how to|how do|address|account|settings|password|from [a-z]|about my email security)\b",q) and not re.search(r"\b(that|this|alert|notification)\b",q):
        return
    index=next((i for i,w in enumerate(("first","second","third","fourth","fifth")) if w in q.split()),None)
    target="alert"
    if index is None and not re.search(r"\b(that|this|notification|alert|notified)\b",q):
        if "important" in q: target="important"
        elif "unread" in q: target="unread"
        elif re.search(r"\b(latest|last|recent|new|my|inbox)\b",q) and "just" not in q: target="latest"
    if index is not None and re.search(r"\b(unread|latest|recent|important)\b",q):
        target="unread" if "unread" in q else "important" if "important" in q else "latest"
    if target!="alert" and "important" in q and "unread" in q:
        target="important unread"
    if target!="alert" and index is None and re.search(r"\b(?:emails|mails|unread mail|unread gmail)\b",q):
        amount=re.search(r"\b([1-5]|one|two|three|four|five)\b",q)
        count=3
        if amount:
            count=int(amount[1]) if amount[1].isdigit() else ("one","two","three","four","five").index(amount[1])+1
        if count>1:
            return target,None,q.startswith("read"),q.startswith("who "),count
    return target,index,q.startswith("read"),q.startswith("who ")

def notified(api):
    with closing(alerts.db()) as c:
        rows=c.execute("SELECT id,created FROM alerts WHERE kind='mail' AND created=(SELECT max(created) FROM alerts WHERE kind='mail') ORDER BY rowid").fetchall()
    if not rows:
        return []
    when=datetime.fromisoformat(rows[0][1])
    start=int((when-timedelta(minutes=35)).timestamp())
    end=int((when+timedelta(minutes=2)).timestamp())
    params={"q":f"after:{start} before:{end}","maxResults":100}
    found={}
    for _ in range(3):
        page=api.api("GET",google.MAIL+"messages",params)
        for item in page.get("messages",[]):
            mid=item["id"]
            found[hashlib.sha256(("mail"+mid).encode()).hexdigest()]=mid
        if not page.get("nextPageToken") or all(key in found for key,_ in rows):
            break
        params["pageToken"]=page["nextPageToken"]
    return [found.get(key) for key,_ in rows]

def answer(intent):
    try:
        api=google.restore()
        if intent[0]=="digest":
            from core.daily_mail import summary
            return pair(summary(api))
        target,index,read,sender_only=intent[:4]
        count=intent[4] if len(intent)>4 else 1
        if target=="alert":
            ids=notified(api)
            if not ids:
                return pair("I couldn't match a Gmail alert. Say read my latest email to check the inbox.")
            if len(ids)>1 and index is None:
                lines=[f"The alert included {len(ids)} emails. Say read the first email or read the second email."]
                for n,mid in enumerate(ids[:5],1):
                    if mid:
                        row=api.metadata(mid)
                        lines.append(f"{n}. {row['sender'][:80]} — {row['subject'][:100]}")
                return "\n".join(lines),lines[0]
            if (index or 0)>=len(ids) or not ids[index or 0]:
                return pair("I couldn't retrieve that specific email. Say read my latest email to check the inbox.")
            row=api.metadata(ids[index or 0])
        else:
            query="in:inbox"+{"latest":"","unread":" is:unread","important":" is:important","important unread":" is:important is:unread"}[target]
            rows=api.inbox(query,max(count,(index or 0)+1))
            if not rows:
                return pair("No matching email in your Gmail inbox.")
            if index is not None and index>=len(rows):
                return pair("There aren't that many matching emails.")
            if count>1:
                return recent_list(api,rows,read,sender_only,target)
            row=rows[index or 0]
        name,address=parseaddr(row["sender"])
        title=google.clean(row["subject"])[:180]
        header=f"From {row['sender']}\n{title}\n{row['date']}"
        intro="From "+(name or address or "an unknown sender")[:85]+". "
        body="" if sender_only else api.body(row)
        shown=header+"\n\n"+body
        if re.search(r"\b(?:otp|passcode|one.time|verification code|security code|login code|password reset|sign.in code)\b",shown,re.I):
            return shown,"This looks like a security email. I've shown it privately in ORION."
        excerpt=google.clean(re.split(r"\n(?:On .{1,300}wrote:|From: |-{3,} Original Message)",body,maxsplit=1)[0])
        excerpt=re.sub(r"https?://\S+","",excerpt)
        limit=1600 if read else 350
        if len(excerpt)>limit:
            excerpt=excerpt[:limit].rsplit(" ",1)[0]+". The rest is in ORION."
        spoken=intro if sender_only else intro+title+". "+excerpt
        return shown,re.sub(r"\b\d{6,8}\b","[number omitted]",spoken)
    except google.Notice as exc:
        if "connect" in str(exc).lower():
            return pair("Please reconnect Gmail in ORION's Google panel.")
        return pair("Gmail couldn't retrieve that message. Check the Google panel.")
    except Exception:
        return pair("I couldn't reach Gmail. Check the Google connection in ORION.")

def pair(text):
    return text,text



def recent_list(api,rows,read,sender_only,target):
    from concurrent.futures import ThreadPoolExecutor
    def preview(row):
        if sender_only or not read:
            return ""
        try:
            return api.body(row)
        except Exception:
            return "Preview unavailable."
    with ThreadPoolExecutor(max_workers=3) as pool:
        bodies=list(pool.map(preview,rows))
    shown=[]
    spoken=[]
    for number,(row,body) in enumerate(zip(rows,bodies),1):
        name=parseaddr(row["sender"])[0] or row["sender"]
        title=google.clean(row["subject"])[:140]
        excerpt=google.clean(re.sub(r"https?://\S+","",body))
        shown.append(f"{number}. From {row['sender']}\n{title}\n{row['date']}\n{excerpt[:650]}")
        if re.search(r"\b(otp|passcode|one.time|verification code|security code|login code|password reset|sign.in code|authentication code)\b",title+" "+body,re.I):
            spoken.append(f"{number}. Security email. Details are on screen.")
        else:
            words=f"{number}. From {name[:70]}."
            if not sender_only:
                words+=" "+title+". "+excerpt[:200].rsplit(" ",1)[0] if len(excerpt)>200 else " "+title+". "+excerpt
            spoken.append(re.sub(r"\b\d{4,8}\b","[number omitted]",words))
    head=f"Here are the {len(rows)} most recent matching emails." if len(rows)>1 else "One matching email."
    return head+"\n\n"+"\n\n".join(shown),head+" "+" ".join(spoken)
