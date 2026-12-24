"""Run with Buddy's Python to rebuild from these examples only."""
from intent import *
from collections import Counter
samples={
"battery":"battery|battery level|battery percentage|how much battery is left|laptop charge|power left|battery status|how much charge is remaining|check my laptop battery|laptop battery kitni hai|kitna charge hai|battery batao|remaining battery|battery percent|battrey status|battery left|laptop power level|laptop battery remaining|battery kitni bachi hai|check battery life",
"storage":"storage|disk space|free space|storage left|laptop storage status|free disk space|how much space is available|available storage|how many gb are free|space left on my drive|free storage on laptop|kitni storage hai|disk space kitna hai|storage kitni bachi hai|drive capacity remaining|how much space do i have left|storage batao|free laptop space",
"tasks":"tasks|my tasks|pending tasks|list tasks|open tasks|show my tasks|todo list|my to do list|unfinished tasks|what tasks are left|tasks remaining|do i have any tasks|tasks dikhao|mere tasks batao|todos|my pending tasks|what are my open tasks|any tasks left|remaining tasks|current tasks",
"notes":"notes|my notes|recent notes|show notes|saved notes|list my notes|latest notes|read my notes|what are my notes|notes dikhao|meri notes batao|saved memos|my memos|notes batao|read notes|all notes|do i have any notes|any notes|list notes|notes please",
"code":"debug my python code|fix this code|write a function|program in python| javascript code|implement a class|write a sql query|debug this exception|explain this traceback|python script|help me code|build a python program|html css layout|fix my javascript|c++ program|java coding question|syntax error|python recursion|write code|debug this function",
"chat":"hi mate|how are you|tell me a joke|help me study|summarize this topic|what is machine learning|how to study|what is a battery|fix battery drain|increase disk space|create a note|delete my notes|write notes on physics|explain tasks|why is storage full|send my tasks|phone charge|what is a disk|plan my week|who are you|how to make notes|set a reminder|open youtube|help with homework|what is the weather|take a note|tell me about space|clear storage|why is my battery low|battery health|write an email|make a task list|send a message|what about that|explain more|how does it work"}
def training():
    rows={}
    for label,lines in samples.items():
        for phrase in lines.split("|"):
            for prefix in ("","orion ","please ","hey mate "):
                rows[clean(prefix+phrase)]=label
    return rows

if __name__=="__main__":
    rows=training()
    counts=Counter(k for phrase in rows for k in features(phrase))
    vocab=sorted(counts)
    ids={k:i for i,k in enumerate(vocab)}
    idf=np.array([1+np.log((1+len(rows))/(1+counts[k])) for k in vocab])
    X=np.zeros((len(rows),len(vocab)))
    for i,text in enumerate(rows):
        for k,v in features(text).items():X[i,ids[k]]=v
    X*=idf
    X/=np.linalg.norm(X,axis=1,keepdims=True)
    y=np.eye(len(LABELS))[[LABELS.index(k) for k in rows.values()]]
    coef=X.T@np.linalg.solve(X@X.T+.45*np.eye(len(X)),y)
    np.savez_compressed(FILE,vocab=vocab,coef=coef.astype("f"),idf=idf.astype("f"))
    print(len(rows),"examples",len(vocab),"features",FILE.stat().st_size,"bytes")

