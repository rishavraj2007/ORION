"""One private, on-demand inference process. No network listener or file writes."""
import threading, subprocess, atexit, sys, os, json, queue
from pathlib import Path
from mini.examples import answers
ROOT=Path(__file__).resolve().parent
PY=ROOT/"mini/.venv/Scripts/python.exe"
lock=threading.RLock()
child=None
timer=None

def unload():
    global child,timer
    with lock:
        if timer:timer.cancel()
        if child and child.poll() is None:child.terminate()
        child=timer=None

atexit.register(unload)

def mini_answer(question):
    global child,timer
    if len(question)>160 or "<|" in question:return "other"
    with lock:
        if timer:timer.cancel()
        try:
            if child is None or child.poll() is not None:
                child=subprocess.Popen([str(PY),"-E","-B","-u",str(ROOT/"mini/infer.py")],cwd=ROOT,
                    stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,
                    encoding="ascii",creationflags=subprocess.CREATE_NO_WINDOW)
            child.stdin.write(json.dumps(question)+"\n")
            child.stdin.flush()
            result=queue.Queue()
            def read(proc):
                try:result.put(proc.stdout.readline())
                except Exception:result.put("")
            threading.Thread(target=read,args=(child,),daemon=True).start()
            value=json.loads(result.get(timeout=65))["label"]
            return value if value in answers else "other"
        except Exception:
            unload()
            return "unavailable"
        finally:
            if child:
                timer=threading.Timer(150,unload)
                timer.daemon=True
                timer.start()

