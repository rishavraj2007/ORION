import os,tempfile
os.environ["QT_QPA_PLATFORM"]="offscreen"
os.environ["QT_QPA_FONTDIR"]="C:/Windows/Fonts"
from desktop import *
from PySide6.QtWidgets import QListWidget,QLineEdit
from unittest.mock import patch
app=QApplication([])
with tempfile.TemporaryDirectory() as d:
    org=Organizer(Path(d))
    w=Desktop(org);w.show();app.processEvents()
    w.grab().scaledToWidth(760,Qt.SmoothTransformation).save(str(HERE.parent/"outputs/desktop-home.png"))
    def ask(q):
        w.ask(q)
        end=time.time()+5
        while w.busy and time.time()<end:app.processEvents();time.sleep(.01)
        assert not w.busy
    ask("add task finish the drawing")
    assert len(org.entries("task"))==1
    ask("save note sample note")
    ask("delete my notes")
    assert len(org.entries("note"))==1
    w.showpage(1)
    assert w.lists["task"].count()==1
    w.showpage(2)
    assert w.lists["note"].item(0).text()=="sample note"
    w.showpage(0)
    with patch('desktop.mini_answer',return_value='name'):ask("who are you")
    assert "ORION Mini" in w.chat.toPlainText()
    with patch("desktop.ollama",return_value={"message":{"content":"mock"}}):
        ask("debug my python code")
        assert "Nemotron" in w.chat.toPlainText()
    w.reset()
    assert w.context==[]
    w.close()
print("Desktop checks passed")

