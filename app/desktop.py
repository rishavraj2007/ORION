"""ORION Desktop • Windows local companion."""
import sys, os, time, shutil, threading, subprocess, re, html
from pathlib import Path
from PySide6.QtCore import QSettings,Qt,Signal,QTimer,QSize,QLockFile
from PySide6.QtGui import QIcon,QFont,QKeySequence,QShortcut,QPixmap
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QPushButton,
    QLabel,QTextBrowser,QLineEdit,QComboBox,QStackedWidget,QListWidget,QListWidgetItem,QMessageBox,QFrame,QCheckBox)
from bridge import HERE,BUDDY,Organizer,ollama,MODEL,NVIDIA,battery,route
from mini_client import mini_answer,answers

def reply(text,selected,org,context):
    kind=route(text) if selected in ("Auto","ORION Mini") else "chat"
    clean=" ".join(text.lower().strip("!?. ").split())
    if selected in ("Auto","ORION Mini"):
        if kind=="battery":
            level=battery()
            return "Laptop",f"Battery is at {level}%." if level is not None else "Battery status unavailable."
        if kind=="storage":return "Laptop",f"{shutil.disk_usage(BUDDY).free/2**30:.1f} GiB free on the ORION drive."
        if kind in ("tasks","notes"):
            rows=org.entries(kind[:-1])
            return "Organizer",f"{len(rows)} {kind}"+("\n"+"\n".join("• "+t for _,t in rows[:10]) if rows else "")
        if re.search(r"\b(send|delete|erase|remove|shutdown|restart|buy|transfer|pay|email|publish)\b",clean):
            return "ORION",answers["limits"]
        for prefix,category in (("add task ","task"),("save note ","note")):
            if clean.startswith(prefix):
                body=text.strip()[len(prefix):].strip()
                if body:return "Organizer",org.add(category,body)
        if clean in ("open notepad","open calculator"):
            target="notepad.exe" if clean.endswith("notepad") else "calc.exe"
            subprocess.Popen([str(Path(os.environ["SystemRoot"])/"System32"/target)])
            return "Laptop","Launch requested for "+clean[5:]+"."
        if selected=="ORION Mini" or (kind!="code" and len(clean)<=100 and re.search(r"\b(hello|hi+|hey|orion|yourself|your name|who are you|thanks|thank|bye|goodbye|how are you|kaise ho|pair|wifi|mobile data|qr|tasks?|notes?|help|commands|features|what can you do)\b",clean)):
            label=mini_answer(text)
            if label=="well" and re.search(r"\b(who|built|made|trained)\b",clean):
                label="name" if "who" in clean else "other"
            if label in answers and not answers[label].startswith("["):
                return "ORION Mini",answers[label]
            if selected=="ORION Mini":
                return "ORION Mini","Mini is unavailable. Check the local model files." if label=="unavailable" else "I'm not sure about that request. Try Auto for a broader answer."
        selected="Nemotron" if kind=="code" else "Gemma"
    messages=[{"role":"system","content":"You are ORION, a local Windows assistant. Answer briefly and clearly. You are in chat mode with no external tools. Never claim actions or results."}]
    for q,a in context[-3:]:
        messages.extend([{"role":"user","content":q[:600]},{"role":"assistant","content":a[:1000]}])
    messages.append({"role":"user","content":text})
    data=ollama("/api/chat",{"model":MODEL if selected=="Gemma" else NVIDIA,"messages":messages,"stream":False,"think":False,"options":{"num_predict":420}})
    return selected,data["message"]["content"] or "No answer returned."

CSS="""
QWidget{background:#0b1220;color:#edf3ff;font-family:'Segoe UI';font-size:15px}
#side,#side QLabel{background:#101d30}
#brand{font-size:21px;font-weight:800;letter-spacing:4px}
#heading{font-size:27px;font-weight:700}
#eyebrow{color:#83edce;font-size:12px;font-weight:700;letter-spacing:2px}
#dim{color:#9bafc8;font-size:13px}
QPushButton,QComboBox{border:1px solid #263952;background:#15243a;padding:10px 15px;border-radius:10px}
QPushButton:hover,QComboBox:hover{background:#243958;border-color:#477597}
QPushButton:checked{color:#91f8dd;border-color:#2b635e;background:#153939}
QPushButton:disabled{color:#8a9ab1}
QPushButton#primary{background:#8df2d3;color:#0a282a;font-weight:700;border:0}
QPushButton#primary:hover{background:#baffeb}
QLineEdit{background:#122238;padding:13px 15px;border:1px solid #304968;border-radius:12px}
QLineEdit:focus{border:1px solid #8df2d3}
QTextBrowser,QListWidget{border:none;background:transparent;font-size:16px}
QListWidget::item{padding:14px;background:#122238;margin:3px;border-radius:9px}
QListWidget::item:selected{background:#205060}
QScrollBar:vertical{width:9px;background:#0b1220} QScrollBar::handle:vertical{background:#36465d;border-radius:4px}
"""
def label(s,style=""):
    w=QLabel(s);w.setObjectName(style);w.setWordWrap(True);return w
def button(s,fn,style=""):
    w=QPushButton(s);w.setObjectName(style);w.clicked.connect(fn);w.setCursor(Qt.PointingHandCursor);return w

class Desktop(QMainWindow):
    result=Signal(str,str,str)
    def __init__(self,org=None):
        super().__init__()
        self.org=org or Organizer()
        self.setWindowTitle("ORION Desktop")
        self.setWindowIcon(QIcon(str(HERE/"icon.png")))
        self.setStyleSheet(CSS)
        self.resize(1060,740);self.setMinimumSize(840,620)
        frame=QWidget();self.setCentralWidget(frame)
        layout=QHBoxLayout(frame);layout.setContentsMargins(0,0,0,0);layout.setSpacing(0)
        left=QFrame();left.setObjectName("side");left.setFixedWidth(206);layout.addWidget(left)
        side=QVBoxLayout(left);side.setContentsMargins(18,32,18,24);side.setSpacing(11)
        brand=QHBoxLayout();logo=QLabel();logo.setPixmap(QPixmap(str(HERE/"icon.png")).scaled(38,38,Qt.KeepAspectRatio,Qt.SmoothTransformation))
        brand.addWidget(logo);brand.addWidget(label("ORION","brand"),1);side.addLayout(brand);side.addSpacing(25)
        self.nav=[]
        for i,title in enumerate(("Assistant","Tasks","Notes")):
            b=button(title,lambda checked=False,j=i:self.showpage(j));b.setCheckable(True);side.addWidget(b);self.nav.append(b)
        side.addStretch()
        self.settings=QSettings("ORION","LocalDesktop")
        self.warm=QCheckBox("Preload Mini")
        self.warm.setStyleSheet("background:transparent;color:#abcdde;font-size:13px")
        self.warm.setToolTip("Warm up Mini on startup. It unloads after 150 seconds of inactivity.")
        self.warm.setChecked(self.settings.value("preload", True, type=bool))
        self.warm.toggled.connect(lambda on:self.settings.setValue("preload",on))
        side.addWidget(self.warm)
        side.addSpacing(10)
        side.addWidget(label("COMPANIONS","eyebrow"))
        side.addWidget(button("Phone connection",lambda:self.open_tool("connect")))
        side.addWidget(button("Voice && Gmail",lambda:self.open_tool("buddy")))
        side.addSpacing(12)
        self.stats=label("","dim");side.addWidget(self.stats)
        self.pages=QStackedWidget();layout.addWidget(self.pages)
        self.context=[];self.busy=False;self.lists={}
        self.chatpage()
        for k in ("task","note"):self.organizer(k)
        self.result.connect(self.finish)
        self.timer=QTimer(self,interval=20000,timeout=self.refresh);self.timer.start()
        self.showpage(0)
        QShortcut(QKeySequence("Ctrl+L"),self,activated=self.entry.setFocus)
    def page(self):
        w=QWidget();self.pages.addWidget(w);v=QVBoxLayout(w);v.setContentsMargins(32,32,32,28);v.setSpacing(16);return v
    def chatpage(self):
        v=self.page();head=QHBoxLayout()
        head.addWidget(label("Assistant","heading"));head.addStretch()
        self.model=QComboBox();self.model.addItems(["Auto","ORION Mini","Gemma","Nemotron"]);head.addWidget(self.model)
        self.clear=button("New chat",self.reset);head.addWidget(self.clear);v.addLayout(head)
        self.chat=QTextBrowser();self.chat.setOpenLinks(False);v.addWidget(self.chat,1)
        row=QHBoxLayout()
        for txt in ("What can you do?","Battery level","My tasks"):
            row.addWidget(button(txt,lambda checked=False,q=txt:self.ask(q)))
        row.addStretch();v.addLayout(row)
        self.state=label("","dim");v.addWidget(self.state)
        bottom=QHBoxLayout();self.entry=QLineEdit();self.entry.setMaxLength(1500);self.entry.setPlaceholderText("Ask ORION or type a command…")
        self.entry.returnPressed.connect(self.ask);bottom.addWidget(self.entry)
        self.send=button("Send",lambda:self.ask(),"primary");bottom.addWidget(self.send);v.addLayout(bottom)
        self.reset()
    def reset(self):
        if self.busy:return
        self.context.clear()
        self.welcome=True
        self.chat.setHtml("""<p style='margin-top:60px;color:#8df2d3;font-size:13px;letter-spacing:2px'>LOCAL ASSISTANT</p><p style='font-size:32px;font-weight:700'>What’s on your mind?</p>
        <p style='color:#bdcde2'>Ask a question or take care of a quick task.</p>
        <p style='margin-top:28px;color:#8df2d3'>Try in Auto or ORION Mini</p>
        <p>“Open Notepad”</p><p>“Add task Review my project”</p><p>“Save note Test the mobile dashboard”</p>""")
        self.state.setText("Local processing   /   Chat stays in this window   /   Ctrl+L to type")
    def ask(self,question=None):
        q=(question or self.entry.text()).strip()
        if self.busy or not q:return
        self.busy=True
        if question is None:self.entry.clear()
        self.clear.setEnabled(False);self.send.setEnabled(False)
        if self.welcome:self.chat.clear();self.welcome=False
        self.line("YOU",q)
        self.state.setText("Working locally… The first model load may take a moment.")
        mode=self.model.currentText();history=self.context.copy()
        def run():
            try:name,value=reply(q,mode,self.org,history)
            except Exception:name,value="ORION","I couldn't complete this request. Check your local model service or organizer."
            self.result.emit(q,name,value)
        threading.Thread(target=run,daemon=True).start()
    def line(self,who,value):
        self.chat.append("<p style='color:#8df2d3;font-weight:700;margin-top:20px'>"+html.escape(who)+"</p><p style='margin-bottom:18px'>"+html.escape(value).replace("\n","<br>")+"</p>")
        self.chat.verticalScrollBar().setValue(self.chat.verticalScrollBar().maximum())
    def finish(self,q,name,value):
        self.line(name,value)
        if name in ("Gemma","Nemotron"):self.context=(self.context+[(q,value)])[-3:]
        else:self.context.clear()
        self.state.setText("Answered locally   /   "+name)
        self.busy=False;self.clear.setEnabled(True);self.send.setEnabled(True);self.refresh()
    def organizer(self,k):
        v=self.page();v.addWidget(label("Open tasks" if k=="task" else "Notes","heading"))
        v.addWidget(label("Shared with ORION on your laptop and paired phone.","dim"))
        row=QHBoxLayout();field=QLineEdit();field.setPlaceholderText("New "+k);field.setMaxLength(500);row.addWidget(field)
        def add():
            if not field.text().strip():return
            try:self.org.add(k,field.text());field.clear();self.refresh()
            except Exception:QMessageBox.warning(self,"Organizer","Could not save. Please try again.")
        field.returnPressed.connect(add)
        row.addWidget(button("Add",add,"primary"));v.addLayout(row)
        items=QListWidget();items.setWordWrap(True);self.lists[k]=items;v.addWidget(items)
        if k=="task":
            def done():
                item=items.currentItem()
                if item and item.data(Qt.UserRole):
                    self.org.query("UPDATE entries SET done=1 WHERE id=? AND kind='task'",(item.data(Qt.UserRole),))
                    self.refresh()
            v.addWidget(button("Mark selected task complete",done))
    def showpage(self,i):
        for idx,b in enumerate(self.nav):b.setChecked(idx==i)
        self.pages.setCurrentIndex(i);self.refresh()
        if not i:self.entry.setFocus()
    def refresh(self):
        level=battery()
        self.stats.setText(("Battery   "+str(level)+"%\n" if level!=None else "")+str(shutil.disk_usage(BUDDY).free//2**30)+" GiB free")
        i=self.pages.currentIndex()
        if i==0:return
        k=("task","note")[i-1];w=self.lists[k]
        try:rows=self.org.entries(k)
        except Exception:return
        if rows==getattr(w,"rows",None):return
        w.rows=rows;w.clear()
        for key,text in rows:
            item=QListWidgetItem(text);item.setData(Qt.UserRole,key);w.addItem(item)
        if not rows:w.addItem("No "+("open tasks" if i==1 else "notes")+" yet.")
    def open_tool(self,tool):
        try:
            if tool=="connect":subprocess.Popen([sys.executable,str(HERE/"connect.py")],cwd=HERE)
            else:subprocess.Popen([str(BUDDY/".venv/Scripts/pythonw.exe"),str(BUDDY/"buddy.py")],cwd=BUDDY)
        except OSError:QMessageBox.warning(self,"ORION","The companion app could not open.")
if __name__=="__main__":
    app=QApplication(sys.argv)
    lock=QLockFile(str(HERE/"desktop.lock"))
    if lock.tryLock(0):
        window=Desktop();window.show()
        if window.warm.isChecked():
            QTimer.singleShot(750,lambda:threading.Thread(target=mini_answer,args=("hi",),daemon=True).start())
        app.exec();lock.unlock()


