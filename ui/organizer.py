"""Local lists shared with ORION's voice commands."""
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QTabWidget,
    QTextBrowser, QListWidget, QLineEdit, QPushButton, QLabel, QMessageBox)
from core.organizer import HELP


class OrganizerWindow(QDialog):
    def __init__(self, parent, book):
        super().__init__(parent)
        self.book = book
        self.setWindowTitle("ORION   /   Organizer")
        self.resize(620,530)
        self.setStyleSheet("QDialog,QListWidget,QTextBrowser{background:#081827;color:#DEF6FF;}"
                           "QTabBar::tab{background:#102B40;color:#B4D6E8;padding:10px;}"
                           "QTabBar::tab:selected{background:#22617A;color:white;}")
        layout = QVBoxLayout(self)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        self.lists = [QListWidget() for _ in range(4)]
        for page,name in zip(self.lists,["To do","Completed","Notes","Routines"]):
            self.tabs.addTab(page,name)
        help_page = QTextBrowser()
        help_page.setMarkdown(HELP)
        self.tabs.addTab(help_page,"Commands")
        self.details = QTextBrowser()
        self.details.setMaximumHeight(135)
        layout.addWidget(self.details)
        row = QHBoxLayout()
        self.entry = QLineEdit()
        self.entry.setPlaceholderText("New task")
        self.entry.returnPressed.connect(self.add)
        self.add_button = QPushButton("Add",clicked=self.add)
        self.action = QPushButton("Complete",clicked=self.change)
        for w in (self.entry,self.add_button,self.action):
            row.addWidget(w)
        layout.addLayout(row)
        self.hint = QLabel("Saved on this PC in ORION's data folder.")
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)
        for page in self.lists:
            page.currentRowChanged.connect(self.display)
        self.tabs.currentChanged.connect(self.refresh)

    def showEvent(self,event):
        super().showEvent(event)
        self.refresh()

    def refresh(self,*_):
        i = self.tabs.currentIndex()
        self.entry.setVisible(i in (0,2))
        self.add_button.setVisible(i in (0,2))
        self.entry.setPlaceholderText("New note" if i==2 else "New task")
        self.action.setVisible(i in (0,1,3))
        self.action.setText(["Complete","Reopen","","Remove routine",""][i])
        self.details.setVisible(i!=4)
        self.hint.setText("Say “Create routine study to open Notepad and Calculator”." if i==3 else
                          "Saved locally in ORION's data folder. Use the Commands tab for examples.")
        self.details.clear()
        if i==4:
            return
        page = self.lists[i]
        page.clear()
        self.rows = ([(name,", ".join(targets)) for name,targets in self.book.routines()]
                     if i==3 else self.book.entries("note" if i==2 else "task",done=int(i==1)))
        for key,body in self.rows:
            page.addItem(f"{key}    {' '.join(body.split())[:100]}")
        self.action.setEnabled(bool(self.rows))
        if self.rows:
            page.setCurrentRow(0)

    def display(self,index):
        if index>=0:
            self.details.setPlainText(self.rows[index][1])

    def change(self):
        i = self.tabs.currentIndex()
        if i not in (0,1,3):
            return
        index = self.lists[i].currentRow()
        if index<0:
            return
        key = self.rows[index][0]
        if i==3:
            if QMessageBox.question(self,"Remove routine",f"Remove {key}?")!=QMessageBox.Yes:
                return
            self.book.query("DELETE FROM routines WHERE name=?",(key,))
        else:
            self.book.query("UPDATE entries SET done=? WHERE kind='task' AND id=?",(1-i,key))
        self.refresh()

    def add(self):
        i = self.tabs.currentIndex()
        if i in (0,2) and self.entry.text().strip():
            self.book.add("note" if i==2 else "task",self.entry.text())
            self.entry.clear()
            self.refresh()
