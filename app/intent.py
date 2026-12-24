"""Local read-only routing. No access to the organizer or model service."""
import re
from pathlib import Path
from functools import lru_cache
import numpy as np

FILE=Path(__file__).with_name("intent.npz")
LABELS=("battery","storage","tasks","notes","code","chat")

def clean(s):
    return " ".join(re.findall(r"[a-z0-9]+",s.casefold()))

def features(s):
    s=clean(s)
    words=s.split()
    out={"w:"+w:1.6 for w in words}
    for w in words:
        w="^"+w+"$"
        for n in (3,4):
            out.update({w[i:i+n]:1 for i in range(len(w)-n+1)})
    return out

@lru_cache(maxsize=1)
def weights():
    with np.load(FILE,allow_pickle=False) as z:
        return dict(zip(z["vocab"].tolist(),range(len(z["vocab"])))),z["coef"],z["idf"]

def route(text):
    s=clean(text)
    if not s or len(s)>300:return "chat"
    vocab,coef,idf=weights()
    pairs=[(vocab[k],v) for k,v in features(s).items() if k in vocab]
    if not pairs:return "chat"
    idx,val=zip(*pairs)
    x=idf[list(idx)]*val
    scores=x@coef[list(idx)]/np.linalg.norm(x)
    j=int(scores.argmax())
    label=LABELS[j]
    if scores[j]<.36 or scores[j]-np.partition(scores,-2)[-2]<.16:return "chat"
    if label in ("chat","code"):return label
    if len(s.split())>14 or re.search(r"\b(delete|clear|finish|mark|change|send|share|add|save|create|write|remove|don t|not|hide|explain|why|improve|fix|extend|buy|phone|android|increase|reduce|health|drain|replace|history|recover|tips|optimize|export|format|how to)\b",s):
        return "chat"
    # Never show private organizer data based on a fuzzy match alone.
    if label in ("notes","tasks"):
        nouns="notes|memos" if label=="notes" else "tasks|todos|to do list|todo list"
        if not re.fullmatch(r"(?:(?:hey|mate|orion|can|could|you|please|tell|show|me|my|all|the|list|what|are|is|open|pending|unfinished|recent|latest|saved|read|out|get|display|any|remaining|fetch|do|i|have|give|current|your|bring|up|meri|mere|dikhao|batao|kya|hai|hain|kitne|saare|dekhna|kaun|se|abhi|baki|left|today|or|and|right|now)\s+)*(?:"+nouns+r")(?: (?:please|left|pending|today|now|open|remaining|dikhao|batao|kya|hai|hain|baki|do|i|have|are|there|right|mate))*",s):
            return "chat"
    return label

