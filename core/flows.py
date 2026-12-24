"""Save only explicitly named, prevalidated routine steps."""
import re
from core.store import load,save

def route(cmd):
    if cmd in {"show workflows","list workflows","my workflows"}:
        return ("list","")
    if cmd.startswith(("save workflow ","create workflow ")):
        return ("save",cmd)
    if cmd.startswith(("run workflow ","start workflow ")):
        return ("run",cmd.split(" ",2)[2])

def parse(steps):
    from core.shortcuts import action
    parts=re.split(r" (?:and )?then ",steps)
    if not 1<=len(parts)<=5:
        return
    actions=[action(part) for part in parts]
    if all(actions) and all(k in {"open","search","focus"} for k,v in actions):
        return actions

def handle(request,commands,tools):
    from core.shortcuts import perform
    op,arg=request
    saved=load("workflows.json",{})
    if op=="list":
        return "\n".join(f"{name}: {steps}" for name,steps in saved.items()) or "No workflows saved."
    if op=="save":
        m=re.fullmatch(r"(?:create|save) workflow (?:called )?([\w -]{1,35}?) to (.+)",arg)
        if not m or len(m[2])>400 or not parse(m[2]):
            return "Try save workflow study to open Notepad then start focus for 25 minutes."
        name,steps=m.groups()
        if name in saved:
            return "That workflow already exists. Choose another name."
        saved[name]=steps
        save("workflows.json",saved)
        return f"Saved. Say run workflow {name}." if load("workflows.json",{}).get(name)==steps else "Couldn't save workflow."
    actions=parse(saved.get(arg,""))
    if not actions:
        return "No matching supported workflow. Say list workflows."
    return perform(actions,"",commands,tools)

