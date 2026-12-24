"""Match Windows media sessions by browser and track, never send global keys."""
import asyncio
import re
import time
from difflib import SequenceMatcher

def normalized(title):
    return " ".join(re.findall(r"\w+", title.casefold()))

def matches(title,actual):
    a,b=normalized(title),normalized(actual)
    return bool(a and b) and (a==b or SequenceMatcher(None,a,b).ratio()>=.85)

async def session(manager,title):
    hits=[]
    for s in manager.get_sessions():
        source=s.source_app_user_model_id.casefold()
        if source not in {"chrome","msedge","microsoft edge","firefox","brave","opera"}:
            continue
        media=await s.try_get_media_properties_async()
        if media and matches(title,media.title):
            hits.append(s)
    return hits[0] if len(hits)==1 else None

async def command(title,action):
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
    manager=await Manager.request_async()
    end=time.monotonic()+(6 if action=="verify" else 1)
    attempted=False
    while True:
        s=await session(manager,title)
        if s:
            status=s.get_playback_info().playback_status.name
            if action=="status":
                return status
            if action=="pause" and status=="PAUSED":
                return status
            if action!="pause" and status=="PLAYING":
                return status
            if not attempted:
                if action=="pause" and status=="PLAYING":
                    await s.try_pause_async()
                    attempted=True
                elif action in {"resume","verify"} and status=="PAUSED":
                    await s.try_play_async()
                    attempted=True
        if time.monotonic()>=end:
            return "UNKNOWN"
        await asyncio.sleep(.35)

def check(title,action):
    try:
        return asyncio.run(bounded(title,action))
    except Exception:
        return "UNKNOWN"

async def bounded(title,action):
    return await asyncio.wait_for(command(title,action),timeout=8)

