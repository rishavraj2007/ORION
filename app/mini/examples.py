# Curated examples only. No user records or chat logs.
answers={
"hello":"Hey mate, I'm ORION. What would you like to do?",
"well":"I'm ready to help, mate. How are you doing?",
"name":"I'm ORION, your local Windows assistant.",
"help":"I can check your laptop battery, free space, tasks and notes. Try 'show my tasks'.",
"thanks":"You're welcome, mate!",
"bye":"See you later, mate!",
"pair":"Open ORION Connect on your laptop, connect both devices to Tailscale and scan the new QR code in Chrome.",
"network":"Different networks are fine. Keep Tailscale connected on both devices and your laptop awake with ORION Connect running.",
"taskhelp":"Open Home, type your task and tap Add. It will appear in the laptop organizer.",
"notehelp":"Open Notes, type your idea and tap Save. It will appear in the laptop organizer.",
"limits":"I can't perform that action from this chat. No changes were made.",
"battery":"[battery]","storage":"[storage]","notes":"[notes]","tasks":"[tasks]","other":"[other]"}
phrases={
"hello":"hi|hello|hey|hey mate|hi buddy|hello orion|good evening|good afternoon|good morning|hii mate|namaste|hi there|wassup|hey there",
"well":"how are you|how are you doing|how is it going|how are you mate|how do you feel|kaise ho|kya haal hai|how's it going|are you okay|you good",
"name":"who are you|your name|tell me about yourself|what's your name|what are you|introduce yourself|tum kaun ho|apna naam batao|what is your name|who is orion|what should i call you",
"help":"what can you do|help|show commands|help me use orion|commands|what can i ask you|list your features|how can you help me|what are your capabilities|kya kar sakte ho|how do i use orion",
"thanks":"thanks|thank you|thanks mate|thank you so much|dhanyavad|shukriya|appreciate it|thanks a lot|thank you buddy",
"bye":"bye|goodbye|see you|good night|talk later|take a break|see you soon|catch you later|bye bye",
"pair":"how do i pair my phone|how to connect my android|pairing instructions|where is my qr code|how to scan the qr|how do i connect to orion|pair my phone|help me pair|connect phone to laptop|how to setup orion connect",
"network":"does mobile data work|do i need the same wifi|can i use different networks|will it work on 5g|can i connect from college|does it need wifi|can i connect remotely|does orion need same network|can i use it away from home|can i use mobile data",
"taskhelp":"how do i add a task|create a task|add task|how can i make a todo|add a task for tomorrow|make a new task|add buy bread to my tasks|create todo|task kaise banau|put homework on my task list",
"notehelp":"how to save a note|save a note|make a note|add note|how can i take notes|write down an idea|note this down|save a new memo|create a note for me|note kaise banau",
"limits":"delete my notes|clear tasks|erase all data|send a message|send email|send my notes|buy a laptop|open youtube|shutdown pc|delete task|pay my bills|restart windows|open chrome|share my files|change my password|send mail to mom",
"battery":"battery|laptop battery|how much charge remains|battery percentage|remaining battery|kitni battery hai|battery level|laptop charge kitna hai|check charge|battery status|battery kitni bachi hai",
"storage":"storage|how much storage is left|disk space|free space|how many gb available|disk space left|storage batao|free storage|available space|storage kitni hai",
"tasks":"show my tasks|open tasks|tasks|my todos|what tasks do i have|list pending tasks|show my to do list|mere tasks dikhao|my tasks|remaining tasks",
"notes":"notes|my notes|recent notes|show notes|read my saved notes|list notes|notes dikhao|latest notes|read notes|list my memos",
"other":"tell me a joke|how are solar panels made|explain python|write a program|code a function|what time is it|plan my day|when is my meeting|summarize an email|how to save battery|what is battery health|explain gravity|how to improve wifi|write notes on robotics|how does a computer work|task scheduling in linux|teach me math|what is a network|why is the sky blue|what is your favorite color|what is an api|write a story|how can i free disk space|what is a note|tell me about india|what is ai|how are drones built|hello world in python|how do i build a robot|what is the weather"}
test={
"hello":"hello mate|hii|good morning buddy","well":"how are you today|kaise ho mate","name":"can you introduce yourself|what do i call you|who are you mate","help":"tell me your features|which commands do you support|how can you help",
"thanks":"many thanks|thanks buddy","bye":"bye mate|see you tomorrow","pair":"where can i scan the pairing code|how can i link my phone","network":"will this work over mobile data|do both devices have to use the same wifi","taskhelp":"how can i add a new task|make a todo for groceries","notehelp":"how do i create a note|add a quick note","limits":"delete all my tasks|send my friend an email|turn off my pc","battery":"battery kitni hai|what is my battery level","storage":"how much free space do i have|available disk space","notes":"show me all my notes|list saved notes","tasks":"any pending tasks|what are my open tasks","other":"what is machine learning|explain photosynthesis|write a python script|how can i improve battery life|why is wifi slow|give me dinner ideas|how are you built"}
def rows(group,prefixes):
    return list(dict.fromkeys((prefix+q,k) for k,v in group.items() for q in v.split("|") for prefix in prefixes))
train=rows(phrases,["","orion ","hey orion "])
holdout=rows(test,[""])
assert not {q for q,k in train}&{q for q,k in holdout}
def prompt(q):
    return "<|im_start|>user\n"+q.strip().lower()+"<|im_end|>\n<|im_start|>assistant\n"

