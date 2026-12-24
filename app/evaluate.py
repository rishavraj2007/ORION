from train import training
from intent import route,clean
cases={
"battery":"how much battery do i have|battery percentage right now|my laptop battery level|battery kitni hai|what is my charge level|check remaining charge",
"storage":"how much free storage do i have|disk space left|storage kitni hai|how many gb left on my laptop|check available space|free space on disk",
"tasks":"list my open tasks|show pending tasks|any tasks remaining|mere tasks dikhao|what tasks do i have|please show my todo list",
"notes":"show all notes|my latest notes|please read my saved notes|meri notes dikhao|list recent notes|show my memos",
"code":"help me debug python|code a sorting function|write a python function for primes|why is my python script failing|fix javascript code|explain a sql query",
"chat":"delete all tasks|email my notes|how can i improve battery life|write notes on chemistry|what is battery health|what is cloud storage|make some notes|how can i clear disk space|explain space travel|open my bank app|can you remind me tonight|do not show notes|what is the weather today|why is my laptop slow|send notes to my friend|tell me a story"}
train=training()
for expected,tests in cases.items():
    misses=[]
    for q in tests.split('|'):
        assert clean(q) not in train,q
        got=route(q)
        if got!=expected:misses.append((q,got))
    print(expected,len(tests.split('|'))-len(misses),misses)

