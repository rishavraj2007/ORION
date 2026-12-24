"""Resolve spoken music requests to public YouTube watch links."""
import json
from core.transport import check
from core.store import load,save
import re
import webbrowser
from urllib.parse import quote_plus
from urllib.request import urlopen

def song(cmd):
    match=re.fullmatch(r"(?:open (?:youtube|you tube) (?:and then |then |and )?)?play (?:the song |a song called )?(.+?)(?: (?:on|in) (?:youtube|you tube))?(?: please| mate)?",cmd)
    if match:
        if re.search(r"\b(?:then|and (?:send|delete|open|start|search|share|post|email|buy|pay))\b",match[1]):
            return None
        q=match[1].strip(' "\'')
        if not q or len(q)>160 or re.search(r"\b(?:spotify|netflix|apple music|game|games|pause|resume|playlist|chess|movie|video call)\b| and then ",q):
            return
        return q

def search(query):
    query=load("song_aliases.json",{}).get(query,query)
    # Confirmed spoken title and artist correction.
    if query.casefold() in {'jlc by bagi','jealousy by bagi','jlc by baaghi'}:
        query='jealousy by baaghi' 
    url="https://www.youtube.com/results?search_query="+quote_plus(query+" song")
    with urlopen(url,timeout=9) as response:
        page=response.read(6000000).decode("utf-8","replace")
    decoder=json.JSONDecoder()
    candidates=[]
    def words(s):
        return set(re.findall(r"\w+",s.casefold()))-{"by","song","the","a","official","please"}
    from difflib import SequenceMatcher
    def sounds(word):
        word=re.sub("[aeiouy]","",word.lower().replace("gh","g").replace("c","s"))
        return re.sub(r"(.)\1+",r"\1",word)
    keys=words(query)
    title_part,sep,artist=query.partition(" by ")
    def coverage(part,names):
        tokens=words(part) or set(part.split())
        def close(k,n):
            return k==n or (len(k)>=4 and SequenceMatcher(None,k,n).ratio()>=.8) or (
                len(sounds(k))>=3 and sounds(k)==sounds(n))
        return sum(any(close(k,n) for n in names) for k in tokens)/max(1,len(tokens))
    for item in re.finditer(r'"videoRenderer"\s*:\s*',page):
        try:
            video,_=decoder.raw_decode(page,item.end())
            ident=video["videoId"]
            title="".join(x["text"] for x in video["title"]["runs"])
            channel=video.get("ownerText",{}).get("runs",[{}])[0].get("text","")
            if not re.fullmatch(r"[\w-]{11}",ident,re.ASCII) or not video.get("lengthText"):
                continue
            titles=set(re.findall(r"\w+",title.casefold()))
            names=titles | words(channel)
            quality=coverage(title_part,titles)
            artist_score=coverage(artist,names) if sep else 1
            if quality<.65 or artist_score<.65:
                continue
            exact=len(keys & names)/max(1,len(keys))
            score=.45*quality+.25*artist_score+.30*exact
            low=title.lower()
            score+=.12*("official" in low)
            score-=.35*any(k in low and k not in query for k in ("cover","reaction","karaoke","remix","slowed","tutorial"))
            candidates.append((score,ident,title))
            if len(candidates)>=8: break
        except (ValueError,KeyError,IndexError,TypeError):
            continue
    ranked=sorted(candidates,key=lambda x:x[0],reverse=True)
    return list(dict.fromkeys(("https://www.youtube.com/watch?v="+ident+"&autoplay=1",title)
                              for _,ident,title in ranked))

def resolve(query):
    results=search(query)
    return results[0] if results else None



CONTROLS={"pause music":"pause","pause youtube":"pause","pause the song":"pause",
          "resume music":"resume","resume youtube":"resume","resume the song":"resume",
          "what's playing":"status","what is playing":"status","what song is playing":"status",
          "play it again":"replay","replay the song":"replay","play the next result":"next",
          "try the next result":"next","play the second result":"second","play the first result":"first"}

class Player:
    def __init__(self):
        self.choices=[]
        self.index=-1

    def start(self,query):
        self.index=-1
        self.choices=[]
        try:
            self.choices=search(query)
        except (OSError,ValueError):
            pass
        if self.choices:
            return self.open(0)
        if webbrowser.open("https://www.youtube.com/results?search_query="+quote_plus(query)):
            return "I found no confident match. Try the song title and artist."
        return "I couldn't open the browser."

    def open(self,i):
        if not 0<=i<len(self.choices):
            return "No matching result available. Tell me the song and artist."
        url,title=self.choices[i]
        if not webbrowser.open(url):
            return "I couldn't open the browser."
        self.index=i
        if check(title,"verify")=="PLAYING":
            return "Playing "+title[:130]+"."
        return "Opened "+title[:130]+". I couldn't verify playback."

    def control(self,action):
        if self.index<0:
            return "Ask me to play a song on YouTube first."
        if action in {"next","first","second","replay"}:
            return self.open({"next":self.index+1,"first":0,"second":1,"replay":self.index}[action])
        title=self.choices[self.index][1]
        state=check(title,action)
        if state=="UNKNOWN":
            return "I couldn't verify the requested track in a single browser session."
        return state.capitalize()+": "+title[:130]

def alias(cmd):
    match=re.fullmatch(r"remember song (.{1,60}?) as (.{1,120})",cmd)
    if not match:
        return "Say remember song followed by a nickname, then as, the title and artist."
    key,value=match.groups()
    saved=load("song_aliases.json",{})
    if key in saved:
        return "That nickname already exists. Choose another name."
    saved[key]=value
    save("song_aliases.json",saved)
    return "Song nickname saved." if load("song_aliases.json",{}).get(key)==value else "Couldn't save that nickname."

