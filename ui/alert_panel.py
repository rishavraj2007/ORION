from PySide6.QtWidgets import (QDialog,QVBoxLayout,QLabel,QLineEdit,QPushButton,QPlainTextEdit,
    QFormLayout,QTabWidget,QWidget,QMessageBox)
from PySide6.QtCore import Signal,Qt
import secrets,time
from threading import Thread
from core import alerts,phone

class AlertPanel(QDialog):
    sent=Signal(str)
    def __init__(self,parent):
        super().__init__(parent)
        self.settings=parent.settings
        self.setWindowTitle("ORION   /   Notifications")
        self.resize(640,525)
        self.setStyleSheet("QDialog,QWidget{background:#101d30;color:#edf5ff;font-size:14px} QLineEdit,QPlainTextEdit{background:#081423;padding:6px} QPushButton{background:#22617a;padding:9px;border-radius:5px} QPushButton:disabled{background:#39495c} QTabBar::tab{background:#263850;padding:9px} QTabBar::tab:selected{background:#22617a}")
        layout=QVBoxLayout(self)
        self.state=QLabel()
        layout.addWidget(self.state)
        tabs=QTabWidget()
        layout.addWidget(tabs)
        self.log=QPlainTextEdit(readOnly=True)
        tabs.addTab(self.log,"Recent alerts")
        pane=QWidget()
        tabs.addTab(pane,"WhatsApp setup")
        box=QVBoxLayout(pane)
        info=QLabel("Free trial test only. Pair your WhatsApp number in Twilio and use a preset template from Try out WhatsApp. Personalized alerts stay on Windows.")
        info.setWordWrap(True)
        box.addWidget(info)
        form=QFormLayout()
        box.addLayout(form)
        self.fields={}
        for key,title in [("sid","Account SID (AC…)"),("token","Auth token"),("sender","WhatsApp sender (+…)"),("recipient","My WhatsApp (+…)"),("template","Content SID (HX…)")]:
            field=QLineEdit()
            if key=="token":
                field.setEchoMode(QLineEdit.Password)
            self.fields[key]=field
            form.addRow(title,field)
        self.fields["token"].setPlaceholderText("Leave blank to reuse the saved connection")
        self.link=QPushButton("Connect and save on this Windows account")
        self.link.clicked.connect(lambda:self.send(True))
        box.addWidget(self.link)
        self.tabs=tabs
        self.test=QPushButton("Send one free trial template")
        self.test.clicked.connect(lambda:self.send(False))
        box.addWidget(self.test)
        self.feedback=QLabel("Connect checks your previous message without sending another. Windows protects the saved token.")
        self.feedback.setWordWrap(True)
        box.addWidget(self.feedback)
        self.sent.connect(self.finished_test)
        tabs.currentChanged.connect(self.refresh)
        if phone.FILE.exists():
            try:
                saved=phone.read()
                for key in self.fields:
                    if key!="token":
                        self.fields[key].setText(saved[key])
            except Exception:
                pass
        self.refresh()

    def refresh(self,*_):
        self.state.setText("Windows alerts   /   WhatsApp trial   /   "+("Connection saved" if phone.FILE.exists() else "Setup needed"))
        self.log.setPlainText("\n\n".join(f"{d[:16].replace('T',' ')}   |   {status}\n{msg}" for d,msg,status in alerts.history()) or "No alerts yet. Meetings, deadlines, reminders and important emails appear here.")

    def send(self,connect_trial=False):
        cfg={k:v.text().strip() for k,v in self.fields.items()}
        try:
            if not cfg["token"] and phone.FILE.exists():
                saved=phone.read()
                if any(saved[k]!=cfg[k] for k in cfg if k!="token"):
                    raise ValueError("Re-enter your token to change connection details.")
                cfg=saved
            phone.validate(cfg)
        except ValueError as exc:
            self.feedback.setText(str(exc))
            return
        except Exception:
            self.feedback.setText("Enter your Twilio credentials again.")
            return
        if not connect_trial and QMessageBox.question(self,"Confirm my number","Send a test alert to my WhatsApp ending in "+cfg["recipient"][-4:]+"? Uses a free trial unit only.")!=QMessageBox.Yes:
            return
        self.fields["token"].clear()
        self.link.setEnabled(False)
        self.test.setEnabled(False)
        self.feedback.setText("Verifying trial status…")
        def run():
            try:
                result=phone.trial_test(cfg,connect_trial)
            except Exception:
                result="Could not verify the result. Check Twilio logs before retrying."
            self.sent.emit(result)
        Thread(target=run,daemon=True).start()

    def finished_test(self,result):
        self.link.setEnabled(True)
        self.test.setEnabled(True)
        self.refresh()
        self.feedback.setText(result)
