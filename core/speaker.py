"""ORION's soft voice. It is made on this computer, so it is free and works offline."""
import queue
import re
import threading
from pathlib import Path
from threading import Event

from PySide6.QtCore import QThread, Signal

VOICE = "bm_george"          # others: af_bella, af_nicole, bf_emma, bm_george, am_michael
HINDI_VOICE = "hm_omega"    # others: hf_beta, hm_omega
SPEED = 0.95                # 1.0 is normal, lower is slower and calmer
VOLUME = 0.8

MODELS = Path(__file__).resolve().parent.parent / "models"
_engine, _lock = None, threading.Lock()


def engine():
    """Load the voice once and keep it."""
    global _engine
    with _lock:
        if _engine is None:
            from kokoro_onnx import Kokoro
            _engine = Kokoro(str(MODELS / "kokoro-v1.0.onnx"), str(MODELS / "voices-v1.0.bin"))
        return _engine


def speakable(text):
    """Remove links and symbols that sound odd when read aloud."""
    text = re.sub(r"```.*?```", " I have put the code on screen. ", text, flags=re.S)
    text = re.sub(r"\(?\[([^\]]*)\]\(https?://[^)]*\)\)?", "", text)
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"[A-Za-z]:\\\S+", "the folder", text)
    text = text.replace("°C", " degrees Celsius").replace("₹", "rupees ")
    text = re.sub(r"[*_#`>|]+", "", text)
    return text.strip()


def sentences(text):
    """Split into short pieces, so ORION can start talking before all of it is ready."""
    for part in re.split(r"(?<=[.!?।:;])\s+|\n+", text):
        part = part.strip(" -•")
        while len(part) > 220:
            cut = part.rfind(" ", 0, 220)
            cut = cut if cut > 0 else 220
            yield part[:cut]
            part = part[cut:].strip()
        if re.search(r"\w", part):
            yield part


def ready_part(text):
    """How much of an unfinished answer can be spoken already (up to the last full sentence)."""
    if text.count("```") % 2:
        text = text[:text.rfind("```")]
    ends = [m.end() for m in re.finditer(r"[.!?।:;]\s+|\n+", text)]
    return ends[-1] if ends else 0


class Speech(QThread):
    level = Signal(float)
    talking = Signal(bool)          # False while waiting for more words

    def __init__(self, text=None):
        """Give the whole text, or leave it out and use feed() and finish()."""
        super().__init__()
        self.words = queue.Queue()
        self.stopping = Event()
        from core.barge import Monitor
        self.monitor = Monitor()
        self.audible = False
        if text is not None:
            self.feed(text)
            self.finish()

    def feed(self, piece):
        self.words.put(piece)

    def finish(self):
        self.words.put(None)

    def stop(self):
        self.stopping.set()

    def run(self):
        ready = queue.Queue(maxsize=3)
        threading.Thread(target=self.make, args=(ready,), daemon=True).start()
        try:
            self.play(ready)
        except Exception as error:
            print("ORION speech error:", error)
        self.stopping.set()
        self.level.emit(0)

    def make(self, ready):
        def put(item):
            while not self.stopping.is_set():
                try:
                    return ready.put(item, timeout=0.1)
                except queue.Full:
                    pass
        text, more = "", True
        try:
            while more and not self.stopping.is_set():
                try:
                    piece = self.words.get(timeout=0.1)
                except queue.Empty:
                    continue
                more = piece is not None
                text += piece or ""
                cut = ready_part(text) if more else len(text)
                part, text = text[:cut], text[cut:]
                for sentence in sentences(speakable(part)):
                    if self.stopping.is_set():
                        return
                    hindi = re.search(r"[\u0900-\u097F]", sentence)
                    sound, _ = engine().create(
                        sentence, voice=HINDI_VOICE if hindi else VOICE, speed=SPEED,
                        lang="hi" if hindi else "en-gb" if VOICE.startswith("b") else "en-us")
                    put((sentence,sound))
        except Exception as error:
            print("ORION voice error:", error)
        put(None)

    def heard(self, on):
        if on != self.audible:
            self.audible = on
            self.talking.emit(on)

    def play(self, ready):
        import numpy as np
        import sounddevice
        rate, piece = 24000, 960
        with sounddevice.OutputStream(samplerate=rate, channels=1, dtype="float32") as out:
            while not self.stopping.is_set():
                try:
                    sound = ready.get(timeout=0.1)
                except queue.Empty:
                    self.level.emit(0)
                    self.heard(False)
                    continue
                if sound is None:
                    break
                sentence,sound=sound
                with self.monitor.lock:
                    self.monitor.words.append(sentence)
                self.heard(True)
                sound = np.concatenate([sound, np.zeros(rate // 8, "float32")]).astype("float32")
                for i in range(0, len(sound), piece):
                    if self.stopping.is_set():
                        break
                    while self.monitor.pause.is_set() and not self.stopping.is_set():
                        self.msleep(10)
                    if self.stopping.is_set():
                        break
                    block = sound[i:i + piece] * VOLUME
                    self.monitor.add(block)
                    self.level.emit(min(1.0, float(np.sqrt(np.mean(block ** 2))) * 7))
                    out.write(block.reshape(-1, 1))
            if self.stopping.is_set():
                out.abort()
