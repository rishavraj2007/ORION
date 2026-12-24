"""Google panel. Only direct button clicks can approve delivery or removal."""
import re
from datetime import datetime,timedelta
from email.utils import parseaddr
from threading import Thread,Event
from PySide6.QtCore import Signal,Qt,QTimer,QLockFile
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QTabWidget,QWidget,
    QPushButton,QPlainTextEdit,QLineEdit,QListWidget,QDateTimeEdit,QSpinBox,QFileDialog,
    QDialogButtonBox,QCheckBox)
from core import google_link as g
from core.store import DATA


def row(layout,*items):
    line=QHBoxLayout()
    for item in items:
        line.addWidget(item)
    layout.addLayout(line)


def button(label,fn):
    return QPushButton(label,clicked=lambda checked=False:fn())


class GooglePanel(QDialog):
    result=Signal(object,object,object)
    def __init__(self,parent):
        super().__init__(parent)
        self.setWindowTitle("ORION   /   Gmail and Google Calendar")
        self.resize(800,660)
        self.setStyleSheet("QDialog,QTabWidget::pane,QPlainTextEdit,QListWidget,QDateTimeEdit,QSpinBox{background:#081827;color:#DEF6FF;} QTabBar::tab{background:#102B40;color:#B4D6E8;padding:10px;} QTabBar::tab:selected{background:#22617A;color:white;} QPushButton{padding:6px;} QLabel{color:#CBEFFF;}")
        self.running=False
        self.mail=[]
        self.events=[]
        self.notified=set()
        self.unread=None
        self.account=QLabel("Google account")
        self.account.setTextFormat(Qt.PlainText)
        outer=QVBoxLayout(self)
        self.connect_button=button("Connect Google",self.connect_account)
        self.disconnect_button=button("Disconnect",self.disconnect_account)
        row(outer,self.account,self.connect_button,self.disconnect_button)
        self.notice=QLabel()
        self.notice.setTextFormat(Qt.PlainText)
        self.notice.setWordWrap(True)
        outer.addWidget(self.notice)
        self.tabs=QTabWidget()
        outer.addWidget(self.tabs)
        boxes=[]
        for title in ["Gmail","Compose","Calendar"]:
            page=QWidget()
            self.tabs.addTab(page,title)
            boxes.append(QVBoxLayout(page))
        mail,compose,cal=boxes
        self.search=QLineEdit("in:inbox")
        self.search.returnPressed.connect(self.refresh_mail)
        row(mail,self.search,button("Search",self.refresh_mail),button("Unread",lambda:self.refresh_mail("in:inbox is:unread")))
        self.messages=QListWidget()
        self.messages.currentRowChanged.connect(self.preview)
        mail.addWidget(self.messages)
        self.body=QPlainTextEdit(readOnly=True)
        mail.addWidget(self.body)
        row(mail,button("Read",self.read),button("Reply",self.reply),button("Read / unread",lambda:self.label("UNREAD")),
            button("Star / unstar",lambda:self.label("STARRED")),button("Archive",lambda:self.label("INBOX")),button("Trash",self.trash))
        self.to=QLineEdit(placeholderText="One recipient")
        self.subject=QLineEdit(placeholderText="Subject")
        self.text=QPlainTextEdit(placeholderText="Message")
        for w in [self.to,self.subject,self.text]:
            compose.addWidget(w)
        row(compose,button("Save new Gmail draft",lambda:self.compose(False)),button("Review and send",lambda:self.compose(True)))
        row(cal,button("Today",lambda:self.refresh_events(1)),button("Next 7 days",self.refresh_events),button("Next 30 days",lambda:self.refresh_events(30)))
        self.agenda=QListWidget()
        cal.addWidget(self.agenda)
        self.title=QLineEdit(placeholderText="Personal event title")
        self.start=QDateTimeEdit(datetime.now()+timedelta(hours=1))
        self.start.setDisplayFormat("dd MMM yyyy HH:mm")
        self.start.setCalendarPopup(True)
        self.duration=QSpinBox()
        self.duration.setRange(1,1440)
        self.duration.setSuffix(" min")
        self.duration.setValue(60)
        self.agenda.currentRowChanged.connect(self.select_event)
        cal.addWidget(self.title)
        row(cal,self.start,self.duration)
        row(cal,button("Create event",lambda:self.save_event(False)),button("Update selected",lambda:self.save_event(True)),button("Delete selected",self.delete))
        cal.addWidget(QLabel("PC local time. Changes are limited to your own one-time events without guests."))
        self.monitor=QCheckBox("Check important mail, meetings and deadlines every 5 minutes")
        self.monitor.setChecked(parent.settings.get("google_monitor",False))
        self.monitor.toggled.connect(lambda on:parent.settings.set("google_monitor",on))
        outer.addWidget(self.monitor)
        self.auto=QCheckBox("Add meetings and deadlines from important and scheduling emails")
        self.auto.setChecked(parent.settings.get("auto_schedule",False))
        self.pause_scan=Event()
        self.auto.toggled.connect(self.toggle_auto)
        self.review_ids=[]
        self.schedule_info=QLabel("Last 30 days  /  No scan yet")
        self.schedule_info.setWordWrap(True)
        self.schedule_info.setTextFormat(Qt.PlainText)
        self.review_button=button("Review emails",self.review_emails)
        self.sync_button=button("Check now",self.poll)
        row(outer,self.auto,self.sync_button,self.review_button)
        outer.addWidget(self.schedule_info)
        self.help=QLabel('Setup  ·  Enable <a href="https://console.cloud.google.com/apis/library/gmail.googleapis.com">Gmail</a> and <a href="https://console.cloud.google.com/apis/library/calendar-json.googleapis.com">Calendar</a> in the same project. Create a <a href="https://console.cloud.google.com/auth/clients">Desktop app OAuth client</a>, then select its JSON with Connect Google. <a href="https://myaccount.google.com/connections">Manage access</a>')
        self.help.setOpenExternalLinks(True)
        self.help.setWordWrap(True)
        outer.addWidget(self.help)
        self.result.connect(self.finish)
        self.timer=QTimer(self,interval=300000,timeout=self.poll)
        self.timer.start()
        self.state()
        if g.STORE.exists():
            QTimer.singleShot(3000,self.poll)

    def state(self):
        linked=g.STORE.exists()
        self.tabs.setEnabled(linked and not self.running)
        self.sync_button.setEnabled(linked and not self.running)
        self.review_button.setEnabled(linked and bool(self.review_ids) and not self.running)
        self.auto.setEnabled(linked)
        self.connect_button.setEnabled(not linked and not self.running)
        self.disconnect_button.setEnabled(linked and not self.running)
        if not linked:
            self.account.setText("Not connected")
            self.notice.setText("Choose a Google Desktop OAuth JSON. Never paste your password or token.")
        elif self.account.text() in ("Google account","Not connected"):
            self.account.setText("Google authorization saved")

    def work(self,fn,done,message="Working with Google…",silent=False):
        if self.running:
            return
        self.running=True
        if not silent:
            self.state()
            self.notice.setText(message)
        def run():
            value=error=None
            try:
                value=fn()
            except g.Notice as exc:
                error=str(exc)
            except Exception as exc:
                error=f"{type(exc).__name__}. Check Google before retrying. Reconnect if authorization expired."
            self.result.emit(done,value,error)
        Thread(target=run,daemon=True).start()

    def finish(self,done,value,error):
        self.running=False
        self.state()
        if error:
            if getattr(done,"__name__","")=="scan_finished":
                self.schedule_info.setText("Scan interrupted. "+error)
                if not getattr(self,"scan_error",False):
                    self.parent().tray.showMessage("ORION  /  Google","Automatic check interrupted. Open Google in ORION for details.")
                self.scan_error=True
            self.notice.setText(error)
        else:
            done(value)

    def connect_account(self):
        path=QFileDialog.getOpenFileName(self,"Google Desktop app OAuth JSON","","Google client (*.json)")[0]
        if path:
            def linked(email):
                self.account.setText(email)
                self.refresh_mail()
            self.work(lambda:g.authorize(path),linked,"Complete Google sign-in in your browser within three minutes.")

    def review(self,title,details):
        dlg=QDialog(self)
        dlg.setWindowTitle(title)
        dlg.resize(620,440)
        layout=QVBoxLayout(dlg)
        layout.addWidget(QLabel(title))
        field=QPlainTextEdit(readOnly=True)
        field.setPlainText(details)
        layout.addWidget(field)
        buttons=QDialogButtonBox(QDialogButtonBox.Cancel)
        approve=buttons.addButton(title,QDialogButtonBox.AcceptRole)
        approve.setAutoDefault(False)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        layout.addWidget(buttons)
        buttons.button(QDialogButtonBox.Cancel).setDefault(True)
        return dlg.exec()==QDialog.Accepted

    def disconnect_account(self):
        if self.running or not self.review("Disconnect Google","Remove ORION's saved authorization on this PC? No email or calendar item will be removed. Use Manage access to revoke Google access as well."):
            return
        g.STORE.unlink(missing_ok=True)
        self.mail,self.events=[],[]
        for field in (self.messages,self.agenda,self.body,self.title,self.to,self.subject,self.text):
            field.clear()
        self.search.setText("in:inbox")
        self.review_ids=[]
        self.auto.setChecked(False)
        self.schedule_info.setText("Google disconnected")
        self.notified.clear()
        self.unread=None
        self.state()

    def refresh_mail(self,query=None):
        if query:
            self.search.setText(query)
        q=self.search.text()
        def show(data):
            email,rows=data
            self.account.setText(email)
            self.messages.clear()
            self.mail=rows
            for r in rows:
                self.messages.addItem(("● " if "UNREAD" in r["labels"] else "")+("★ " if "STARRED" in r["labels"] else "")+r["sender"]+"   /   "+r["subject"])
            self.notice.setText(f"{len(rows)} messages shown, up to 12. Select one and press Read.")
        def get():
            api=g.restore()
            return api.profile(),api.inbox(q)
        self.work(get,show,"Checking Gmail…")

    def item(self):
        i=self.messages.currentRow()
        if i<0:
            self.notice.setText("Select a message first.")
            return None
        return self.mail[i]

    def preview(self,i):
        self.body.clear()
        if i>=0:
            r=self.mail[i]
            self.body.setPlainText(r["sender"]+"\n"+r["date"]+"\n"+r["subject"])

    def read(self):
        r=self.item()
        if r:
            def show(value):
                self.body.setPlainText(r["sender"]+"\n"+r["subject"]+"\n\n"+value)
                self.notice.setText("Plain text only. Read status unchanged.")
            self.work(lambda:g.restore().body(r),show)

    def reply(self):
        r=self.item()
        if r:
            if self.text.toPlainText():
                self.notice.setText("Finish or clear the current composition first.")
                return
            self.to.setText(parseaddr(r["sender"])[1])
            self.subject.setText("Re: "+r["subject"])
            self.tabs.setCurrentIndex(1)
            self.notice.setText("New message to sender. Check the address before sending.")

    def label(self,name):
        r=self.item()
        if r:
            add=name!="INBOX" and name not in r["labels"]
            self.work(lambda:g.restore().label(r,[name] if add else [],[] if add else [name]),lambda _:self.refresh_mail())

    def trash(self):
        r=self.item()
        if r and self.review("Move to Gmail Trash",self.account.text()+"\n\n"+r["sender"]+"\n"+r["date"]+"\n"+r["subject"]):
            self.work(lambda:g.restore().trash(r,approved=True),lambda _:self.refresh_mail())

    def compose(self,send):
        to,subject,text=self.to.text().strip(),self.subject.text(),self.text.toPlainText()
        if send and not self.review("Send email",f"From  {self.account.text()}\nTo  {to}\nSubject  {subject}\n\n{text}"):
            return
        def saved(_):
            self.notice.setText("Sent." if send else "New draft saved in Gmail.")
            if send:
                for w in (self.to,self.subject,self.text):
                    w.clear()
        self.work(lambda:g.restore().compose(to,subject,text,send=send,approved=send),saved)

    def refresh_events(self,days=7):
        def show(rows):
            self.agenda.clear()
            self.events=rows
            for e in rows:
                self.agenda.addItem(g.when(e)+"   /   "+g.clean(e.get("summary","Untitled")))
            self.notice.setText(f"{len(rows)} events in {days} day(s).")
        self.work(lambda:g.restore().events(days),show,"Checking Google Calendar…")

    def select_event(self,index):
        if index<0:
            return
        e=self.events[index]
        if not g.editable(e):
            self.notice.setText("View only. Use Google Calendar for shared, recurring or all-day events.")
            return
        start=datetime.fromisoformat(e["start"]["dateTime"]).astimezone()
        end=datetime.fromisoformat(e["end"]["dateTime"]).astimezone()
        self.title.setText(e.get("summary",""))
        self.start.setDateTime(start.replace(tzinfo=None))
        self.duration.setValue(int((end-start).total_seconds()/60))

    def save_event(self,update):
        i=self.agenda.currentRow()
        if update and i<0:
            self.notice.setText("Select an event first.")
            return
        event=self.events[i] if update else None
        self.schedule(self.title.text(),self.start.dateTime().toPython().replace(second=0,microsecond=0),self.duration.value(),event)

    def schedule(self,title,start,minutes,event=None):
        def saved(e):
            self.notice.setText("Saved  ·  "+g.when(e)+"  /  "+g.clean(e["summary"]))
            self.agenda.clear()
            self.events=[]
        self.work(lambda:g.restore().event(title,start,minutes,event),saved,"Checking availability…")

    def delete(self):
        i=self.agenda.currentRow()
        if i<0:
            return
        e=self.events[i]
        if g.editable(e) and self.review("Delete event",self.account.text()+"\n"+g.when(e)+"\n"+g.clean(e.get("summary","Untitled"))):
            self.work(lambda:g.restore().delete_event(e,approved=True),lambda _:self.refresh_events())

    def toggle_auto(self,on):
        self.parent().settings.set("auto_schedule",on)
        if on:
            self.pause_scan=Event()
            QTimer.singleShot(100,self.poll)
        else:
            self.pause_scan.set()
            self.schedule_info.setText("Calendar additions paused.")

    def review_emails(self):
        ids=tuple(self.review_ids)
        if not ids:
            return
        self.tabs.setCurrentIndex(0)
        def get():
            api=g.restore()
            return [api.metadata(mid) for mid in ids]
        def show(rows):
            self.messages.clear()
            self.mail=rows
            for item in rows:
                self.messages.addItem(item["subject"]+"   /   "+item["sender"])
            self.notice.setText("Uncertain dates, updates or conflicts. Select a message and press Read. No events were changed for these messages.")
        self.work(get,show,"Loading review list…")

    def poll(self):
        monitor=self.monitor.isChecked()
        auto=self.auto.isChecked()
        if self.running or not (monitor or auto) or not g.STORE.exists():
            return
        if (DATA/"automation.lock").exists():
            guard=QLockFile(str(DATA/"automation.lock"))
            guard.setStaleLockTime(0)
            if not guard.tryLock(0):
                self.schedule_info.setText("Windows background check in progress")
                QTimer.singleShot(15000,self.poll)
                return
            guard.unlock()
        stop=self.pause_scan
        now=datetime.now()
        daily_due=(monitor and 8<=now.hour<21 and self.parent().settings.get("daily_summary",True)
                   and self.parent().settings.get("last_summary")!=now.date().isoformat())
        def get():
            from core.mail_schedule import scan
            api=g.restore()
            alerts=[]
            if monitor:
                from core import alerts as notifications,phone
                alerts=notifications.collect(api)
                phone.flush()
            daily=None
            if daily_due:
                from core.automation import day_plan,Organizer
                lines=day_plan(api.events(1),Organizer().entries("task"),datetime.now(),False).splitlines()
                daily=lines[0]
                focus=next((line for line in lines if "  #" in line and line[:2].isdigit()),None)
                if focus:
                    daily+=" First suggested focus time "+focus[:5]+"."
            summary=scan(api,enabled=lambda:not stop.is_set()) if auto else None
            return alerts,summary,daily
        self.schedule_info.setText("Checking Google…")
        self.work(get,self.scan_finished,"Checking Google…")

    def scan_finished(self,data):
        alerts,summary,daily=data
        self.scan_error=False
        updates=[]
        if daily:
            self.parent().settings.set("last_summary",datetime.now().date().isoformat())
            updates.append(daily+" Say Plan my day for details.")
        if alerts:
            updates.extend(alerts)
        details="Calendar additions paused."
        if summary:
            report,counts,self.review_ids=summary
            added=sum(v.startswith("Added") for _,v in report)
            pending=sum("review" in v.lower() for _,v in report)
            if added:
                updates.append(f"{added} new calendar entries with reminders.")
            if pending:
                updates.append(f"{pending} emails need review.")
            details=(f"30 days  /  {counts.get('Added Meeting',0)} meetings, "
                     f"{counts.get('Added Deadline',0)} deadlines added. "
                     f"{len(self.review_ids)} emails in review.")
            if len(report)>=20 and self.auto.isChecked():
                QTimer.singleShot(15000,self.poll)
        self.schedule_info.setText(f"Checked {datetime.now():%H:%M}   /   "+details)
        self.notice.setText("Google check complete.")
        self.state()
        if updates:
            self.parent().tray.showMessage("ORION  /  Google"," ".join(updates))

    def route(self,text):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        if self.running:
            self.notice.setText("Google is busy. Nothing else was started. Try again shortly.")
            return
        if not g.STORE.exists():
            self.state()
            return
        c=text.lower().strip(" .!?")
        if c.startswith("schedule ") or "calendar" in c or "schedule" in c or "agenda" in c:
            self.tabs.setCurrentIndex(2)
            if c.startswith("schedule "):
                try:
                    args=g.schedule_command(text)
                except (ValueError,OverflowError):
                    args=None
                if args:
                    self.schedule(*args)
                else:
                    self.notice.setText("Try Schedule study tomorrow at 6 PM for 45 minutes.")
            else:
                self.refresh_events(1 if "today" in c else 7)
        elif "mail" in c or "inbox" in c:
            self.tabs.setCurrentIndex(0)
            self.refresh_mail("in:inbox is:unread" if "unread" in c else "in:inbox")
