"""Listening: waits for the word "ORION", then records until you stop talking.

Both the wake word and the speech-to-text run on this computer. No audio is uploaded.
"""
import json
import re
import queue
import time
from collections import deque
from pathlib import Path
from threading import Event

from PySide6.QtCore import QThread, Signal

RATE = 16000
BLOCK = 800                 # 50 milliseconds of sound
START_WAIT = 14              # seconds to wait for you to begin before going to standby
SILENCE = 1.15               # a pause this long means you have finished
LONGEST = 40                # longest single message, in seconds
WAKE_MODEL = Path(__file__).resolve().parent.parent / "vosk-model-small-en-us-0.15"


def loudness(block):
    import numpy as np
    return float(np.sqrt(np.mean((block.astype("float32") / 32768) ** 2)))


class VoiceThread(QThread):
    state = Signal(str)      # loading, standby, listening, transcribing
    level = Signal(float)    # 0 to 1, moves the circle
    interrupt = Signal(object)
    heard = Signal(str)
    failed = Signal(str)

    def __init__(self):
        super().__init__()
        self.stopping = Event()
        self.playback = None
        self.ignore_until = 0.0
        self.hold = Event()      # set while ORION thinks or speaks, so it can't hear itself
        self.awake = Event()     # set when it should listen straight away
        self.noise = deque([0.0015] * 20, maxlen=60)

    def stop(self):
        self.stopping.set()

    def run(self):
        try:
            self.state.emit("loading")
            import sounddevice
            from vosk import KaldiRecognizer, Model, SetLogLevel
            SetLogLevel(-1)
            wake_model = Model(str(WAKE_MODEL))
            from faster_whisper import WhisperModel
            whisper = WhisperModel("base", device="cpu", compute_type="int8", local_files_only=True)
            interrupt_recognizer=KaldiRecognizer(wake_model,RATE)
            grammar = json.dumps(["orion", "[unk]"])
            sound = queue.Queue(maxsize=900)
            def selected():
                name = getattr(self, "device_name", "")
                if name:
                    for i,d in enumerate(sounddevice.query_devices()):
                        if d["max_input_channels"] and d["name"]==name:
                            return i
            device = selected()
            # Calibrated with the user's Realtek mic. Preserve the default on other inputs.
            if sounddevice.query_devices(device, "input")["name"] == 'Microphone (2- Realtek(R) Audio':
                self.speech_floor = 0.0013
                self.noise = deque([0.00014] * 20, maxlen=60)
            rate = RATE
            try:
                sounddevice.check_input_settings(device=device, channels=1, dtype="int16", samplerate=RATE)
            except sounddevice.PortAudioError:
                rate = int(sounddevice.query_devices(device, "input")["default_samplerate"])
            def capture(data, *_):
                if time.monotonic() < self.ignore_until:
                    return
                playing=self.playback
                if (not self.hold.is_set() or (playing is not None and playing.audible)) and not sound.full():
                    sound.put_nowait(data[:, 0].copy())
            with sounddevice.InputStream(device=device, samplerate=rate, blocksize=round(rate/20),
                                         channels=1, dtype="int16", callback=capture):
                while not self.stopping.is_set():
                    audio=None
                    standby=False
                    if self.hold.is_set():
                        playing=self.playback
                        if playing is None or not playing.audible:
                            self.empty(sound)
                            self.msleep(30)
                            continue
                        from core.barge import listen
                        interrupt_recognizer.Reset()
                        text=listen(self,sound,playing,interrupt_recognizer,
                                    lambda a:decode(whisper,a,getattr(self,"language",None)))
                        self.empty(sound)
                        if not text:
                            continue
                        text=re.sub(r"^(?:stop speaking|stop talking|stop|wait|hold on|one second|listen|pause)[,.!? ]*(?:$|(?=open |play |tell |what |read |show |search |start |can you ))","",text,flags=re.I)
                        if text and not self.stopping.is_set() and not self.hold.is_set():
                            self.hold.set()
                            self.heard.emit(text)
                        continue
                    elif not self.awake.is_set():
                        standby=True
                        self.state.emit("standby")
                        wake = KaldiRecognizer(wake_model, RATE, grammar)
                        audio = self.wait_for_name(sound, wake)
                        if audio is None:
                            continue
                    else:
                        self.state.emit("listening")
                        audio = self.record(sound)
                    if audio is None:
                        continue
                    self.state.emit("transcribing")
                    text = decode(whisper, audio, getattr(self, "language", None), standby)
                    if text is None:
                        self.awake.clear()
                        continue
                    if text and not self.stopping.is_set() and not self.hold.is_set():
                        self.hold.set()         # the window releases this after the reply
                        self.heard.emit(text)
        except Exception as error:
            self.failed.emit(str(error))

    @staticmethod
    def empty(sound):
        while not sound.empty():
            sound.get_nowait()

    def next_block(self, sound):
        try:
            block = sound.get(timeout=0.3)
            if len(block) != BLOCK:
                import numpy as np
                block = np.interp(np.arange(BLOCK)*len(block)/BLOCK, np.arange(len(block)), block).astype("int16")
            return block
        except queue.Empty:
            return None

    def wait_for_name(self, sound, wake):
        import numpy as np
        phrase = deque(maxlen=80)
        while not (self.stopping.is_set() or self.hold.is_set() or self.awake.is_set()):
            block = self.next_block(sound)
            if block is None:
                continue
            self.noise.append(loudness(block))
            phrase.append(block)
            final = wake.AcceptWaveform(block.tobytes())
            words = json.loads(wake.Result() if final else wake.PartialResult())
            if "orion" in words.get("text" if final else "partial", "").split():
                self.awake.set()
                self.state.emit("listening")
                return self.record(sound, list(phrase))
            if final:
                phrase.clear()

    def record(self, sound, prefix=None):
        """Record one message. Returns None if nothing was said or ORION got busy."""
        import numpy as np
        quiet = sorted(self.noise)[len(self.noise) // 4]
        threshold = min(max(getattr(self, "speech_floor", 0.0025), quiet * 2.3), 0.035)
        before = deque(maxlen=8)         # keeps the first syllable
        blocks, talking, started = prefix or [], bool(prefix), time.monotonic()
        silent_blocks = 0
        hits = 0
        while not (self.stopping.is_set() or self.hold.is_set()):
            block, now = self.next_block(sound), time.monotonic()
            if block is None and talking:
                silent_blocks += 6
            if block is not None:
                volume = loudness(block)
                self.level.emit(min(1.0, volume * 9))
                hits = hits + 1 if volume > threshold else 0
                if hits >= 2:
                    if not talking:
                        talking, blocks = True, list(before)
                    silent_blocks = 0
                else:
                    silent_blocks += 1
                (blocks if talking else before).append(block)
            if talking and (silent_blocks * BLOCK >= RATE * SILENCE or len(blocks) >= LONGEST * RATE // BLOCK):
                self.level.emit(0)
                return np.concatenate(blocks).astype("float32") / 32768
            if not talking and now - started > START_WAIT:
                self.awake.clear()       # nobody spoke, go back to standby
                break
        self.level.emit(0)
        return None


def decode(model, audio, language=None, standby=False):
    import numpy as np
    peak = float(np.max(np.abs(audio)))
    if peak < .003:
        return None if standby else ""
    audio = audio * min(10., .85 / peak)
    parts, _ = model.transcribe(audio, language=language, beam_size=4, temperature=0,
                                condition_on_previous_text=False, vad_filter=True,
                                vad_parameters=dict(threshold=.35, min_silence_duration_ms=950,
                                                    speech_pad_ms=350))
    text = " ".join(p.text.strip() for p in parts if p.avg_logprob > -1.25).strip()
    text, count = re.subn(r"^(?:(?:hey|ok|okay)[, ]+)?(?:orion|o'ryan|o ryan|ओरियन|ओरायन)\b[\s,.!?:-]*", "", text, flags=re.I)
    if standby and not count:
        return None
    text = re.sub(r"^(?:no[, ]+)?i (?:meant|said)[, ]+", "", text, flags=re.I)
    return re.sub(r"^(?:ask |use )?(?:nemo tron|nemotron|nemo drawn)\b", "Ask Nemotron", text, flags=re.I)
