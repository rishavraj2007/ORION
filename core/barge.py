"""Short in-memory microphone window during ORION playback."""
from collections import deque
from difflib import SequenceMatcher
from threading import Event,Lock
import re

class Monitor:
    def __init__(self):
        self.pause=Event()
        self.lock=Lock()
        self.samples=deque(maxlen=24)
        self.words=deque(maxlen=3)

    def add(self,block):
        import numpy as np
        # 24 kHz output to 16 kHz reference
        ref=np.interp(np.arange(0,len(block),1.5),np.arange(len(block)),block)
        with self.lock:
            self.samples.append(ref)

    def clean(self,block):
        import numpy as np
        x=block.astype(float)/32768
        with self.lock:
            refs=list(self.samples)
        if not refs:
            return block
        y=np.concatenate(refs)
        if len(y)<len(x):
            return block
        # Estimate speaker delay and remove its correlated component.
        cross=np.correlate(y,x,"valid")
        power=np.cumsum(np.r_[0.,y*y])
        energy=power[len(x):]-power[:-len(x)]
        score=cross/np.sqrt(np.maximum(energy,1e-7)*(x@x+1e-8))
        i=int(np.argmax(abs(score)))
        if abs(score[i])>.22 and energy[i]>1e-6:
            x-=y[i:i+len(x)]*(cross[i]/energy[i])
        return np.clip(x*32768,-32768,32767).astype("int16")

    def echo(self,text):
        words=re.findall(r"\w+",text.casefold())
        if not words:
            return True
        with self.lock:
            reference=re.findall(r"\w+"," ".join(self.words).casefold())
        if not reference:
            return False
        match=SequenceMatcher(None,words,reference,autojunk=False).find_longest_match()
        return match.size>=.75*len(words)

def voiced(block,threshold):
    import numpy as np
    x=block.astype(float)/32768
    x-=x.mean()
    if x@x < threshold**2*len(x):
        return False
    energy=abs(np.fft.rfft(x*np.hanning(len(x))))**2
    return energy[4:180].sum()>.55*energy.sum() and energy.max()<.72*energy.sum()

def listen(voice,sound,speech,recognizer,decode):
    """Keep playing until the recognizer hears words outside the reply.
    Pause reversibly until the full utterance has also passed the echo check.
    """
    import json
    import numpy as np
    monitor=speech.monitor
    recent=deque(maxlen=80)
    floor=max(.0025,sorted(voice.noise)[len(voice.noise)//4]*3)
    def active():
        return (voice.playback is speech and voice.hold.is_set() and
                not voice.stopping.is_set() and not speech.stopping.is_set())
    def heard_words(text):
        words=re.findall(r"\w+",text.casefold())
        if not words or monitor.echo(text):
            return False
        return len(words)>=2 or words[0] in {
            "stop","wait","pause","listen","orion","cancel","open","play","tell","hey","hold","what","how"}
    try:
        while active():
            block=voice.next_block(sound)
            if block is None:
                if not speech.audible:
                    return
                continue
            clean=monitor.clean(block)
            recent.append(clean)
            final=recognizer.AcceptWaveform(clean.tobytes())
            item=json.loads(recognizer.Result() if final else recognizer.PartialResult())
            candidate=item.get("text" if final else "partial","")
            if not heard_words(candidate):
                if final:
                    recent.clear()
                continue
            if sum(voiced(x,floor) for x in list(recent)[-24:])<3:
                continue
            if not active():
                return
            monitor.pause.set()
            blocks=list(recent)
            # Keep the beginning of the new command, dropping older quiet gaps.
            for i in range(len(blocks)-5,5,-1):
                if all(not voiced(x,floor) for x in blocks[i-5:i]):
                    blocks=blocks[i-3:]
                    break
            quiet=0
            for _ in range(800):
                if not active():
                    return
                block=voice.next_block(sound)
                if block is None:
                    break
                clean=monitor.clean(block)
                blocks.append(clean)
                quiet=0 if voiced(clean,floor*.8) else quiet+1
                if quiet>=18:
                    break
            if not active():
                return
            text=decode(np.concatenate(blocks).astype("float32")/32768)
            if not active() or not text or monitor.echo(text):
                return
            # Discard a phrase picked up from the beginning of the assistant's reply.
            parts=text.split()
            for i in range(len(parts)-1,1,-1):
                if monitor.echo(" ".join(parts[:i])):
                    text=" ".join(parts[i:])
                    break
            if not heard_words(text):
                return
            voice.interrupt.emit(speech)
            for _ in range(100):
                if not voice.hold.is_set() or voice.stopping.is_set():
                    break
                voice.msleep(10)
            if not voice.hold.is_set() and voice.awake.is_set() and not voice.stopping.is_set():
                return text
    finally:
        monitor.pause.clear()
