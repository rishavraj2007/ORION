"""The free brain: an AI model running on this computer through Ollama.

It answers normal conversation. Anything needing live information, the computer, or deeper
thinking goes to OpenAI instead. Change the words below to tune what goes where.
"""
import http.client
import json
import os
import re
import subprocess
import threading
import time
from pathlib import Path

MODEL = "gemma4:e2b-it-qat"     # smaller and even faster: "qwen3.5:0.8b"
HANDOVER = "[[API]]"            # the free brain says this when a question is too much for it

# Things only the OpenAI brain can do
LIVE = r"weather|temperature|mausam|rain|news|khabar|score|match|price|rate|cost|stock|gold|" \
       r"today|tonight|tomorrow|yesterday|aaj|kal|latest|current|currently|recent|live|20[2-9]\d|" \
       r"search|google|look up|online|website|near me|train|flight|traffic|result|results"
DO = r"open|launch|close|play|pause|next song|volume|mute|music|song|file|files|folder|save|delete|" \
     r"move|rename|download|downloads|document|documents|desktop|remind|reminder|reminders|alarm|" \
     r"timer|whatsapp|email|mail|screen|screenshot|clipboard|copy|copied|paste|shut ?down|restart|" \
     r"lock|sleep|battery|disk|storage|remember|forget|yaad|find|app|apps|kholo|chalao|bajao|" \
     r"band karo|send|click|type"
HARD = r"code|program|debug|error|bug|solve|equation|prove|derive|calculate|integral|essay|" \
       r"analy[sz]e|compare|medicine|medical|doctor|legal|law|invest|loan|tax"
NEEDS_API = re.compile(rf"\b({LIVE}|{DO}|{HARD})\b", re.I)


def where(text, mode, last_was_api):
    """Returns 'local' or 'api'. This is instant, so it never slows ORION down."""
    if mode in ("Study", "Think") or len(text) > 300 or NEEDS_API.search(text):
        return "api"
    if last_was_api and len(text.split()) <= 6:
        return "api"            # a short follow-up, like "yes" or "explain more"
    return "local"


class LocalBrain:
    """status is 'missing', 'loading' or 'ready'. ORION only uses it when it is 'ready'."""
    def __init__(self):
        self.status = "missing"
        self.loading = threading.Lock()
        self.available = threading.Event()

    def call(self, method, path, body=None, timeout=3):
        link = http.client.HTTPConnection("127.0.0.1", 11434, timeout=timeout)
        try:
            link.request(method, path, json.dumps(body) if body else None,
                         {"Content-Type": "application/json"})
            return json.loads(link.getresponse().read())
        finally:
            link.close()

    def installed(self):
        try:
            return MODEL in [m["name"] for m in self.call("GET", "/api/tags")["models"]]
        except (OSError, ValueError, KeyError, http.client.HTTPException):
            return False

    def wake_soon(self):
        if not self.loading.locked():
            self.available.clear()
            threading.Thread(target=self.wake, daemon=True).start()

    def wake(self):
        """Start Ollama if needed and load the model. Runs in the background."""
        if not self.loading.acquire(blocking=False):
            return                  # already loading
        try:
            program = Path(os.getenv("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
            if not self.installed() and program.exists():
                subprocess.Popen([str(program), "serve"], stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                for _ in range(20):
                    time.sleep(1)
                    if self.installed():
                        break
            if not self.installed():
                self.status = "missing"
                print("Free brain: not installed, or Ollama is not running.")
                return
            self.status = "loading"
            started = time.monotonic()
            print("Free brain: loading...")
            for _ in self.stream([{"role": "user", "content": "Say hello."}], most=20, wait=600):
                pass
            self.status = "ready"
            print(f"Free brain: ready after {time.monotonic() - started:.0f} seconds.")
            for m in self.call("GET", "/api/ps").get("models", []):
                share = 100 * m.get("size_vram", 0) / max(1, m.get("size", 1))
                print(f"Free brain: {m['name']} is {share:.0f}% on the graphics card.")
        except (OSError, ValueError, KeyError, http.client.HTTPException) as error:
            self.status = "missing"
            print("Free brain: could not load:", error)
        finally:
            self.available.set()
            self.loading.release()

    def rest(self):
        """Free the graphics memory when ORION closes."""
        if self.status != "missing":
            try:
                self.call("POST", "/api/generate", {"model": MODEL, "keep_alive": 0}, timeout=2)
            except (OSError, ValueError, http.client.HTTPException):
                pass

    def stream(self, messages, most=350, wait=12):
        """Yields the answer piece by piece. Gives up if nothing arrives for `wait` seconds."""
        link = http.client.HTTPConnection("127.0.0.1", 11434, timeout=wait)
        try:
            link.request("POST", "/api/chat", json.dumps({
                "model": MODEL, "messages": messages, "stream": True, "think": False,
                "keep_alive": "6h",
                "options": {"num_ctx": 4096, "num_predict": most, "temperature": 0.7},
            }), {"Content-Type": "application/json"})
            reply = link.getresponse()
            if reply.status != 200:
                raise OSError(reply.read(300).decode("utf-8", "replace"))
            for line in reply:
                part = json.loads(line)
                if part.get("error"):
                    raise OSError(part["error"])
                if part.get("message", {}).get("content"):
                    yield part["message"]["content"]
                if part.get("done"):
                    if part.get("eval_duration"):
                        print(f"Free brain: {part['eval_count'] / part['eval_duration'] * 1e9:.0f} "
                              "word pieces per second.")
                    break
            else:
                raise OSError("Local answer interrupted")
        finally:
            link.close()
