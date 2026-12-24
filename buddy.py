"""ORION: your personal AI assistant. Open it with the ORION icon on the Desktop."""
import ctypes
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
DATA.mkdir(exist_ok=True)
if sys.stdout is None:          # opened from the icon, so write messages to a file
    try:
        sys.stdout = sys.stderr = open(DATA / "buddy.log", "w", encoding="utf-8", buffering=1)
    except OSError:
        sys.stdout = sys.stderr = open(os.devnull, "w")

try:
    from PySide6.QtCore import QLockFile
    from PySide6.QtGui import QIcon
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    from PySide6.QtWidgets import QApplication


except ImportError as error:
    print("ORION could not start:", error)
    if sys.platform == "win32":
        ctypes.windll.user32.MessageBoxW(
            None, f"ORION's setup is not finished.\n\nOpen the Buddy installation folder and double-click "
                  f"setup.bat, then wait for \"All done\".\n\n({error})", "ORION", 0x30)
    sys.exit(1)

DOOR = "BuddyAssistant"         # lets a second click on the icon open the ORION already running


def main():
    if sys.platform == "win32":     # show ORION's own icon on the taskbar
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ORION.Assistant")
    app = QApplication(sys.argv)
    app.setApplicationName("ORION")
    app.setWindowIcon(QIcon(str(ROOT / "ui" / "buddy.ico")))
    app.setQuitOnLastWindowClosed(False)    # the small circle keeps ORION running

    lock = QLockFile(str(DATA / "buddy.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        knock = QLocalSocket()
        knock.connectToServer(DOOR)
        knock.waitForConnected(1500)
        return

    small = "--small" in sys.argv           # used when Windows starts ORION
    from ui.main_window import BuddyWindow
    window = BuddyWindow()
    QLocalServer.removeServer(DOOR)
    door = QLocalServer()
    door.setSocketOptions(QLocalServer.UserAccessOption)
    door.newConnection.connect(lambda: (door.nextPendingConnection().close(), window.show_full()))
    door.listen(DOOR)
    window.begin(small)
    code = app.exec()
    lock.unlock()
    os._exit(code)              # don't wait for speech that was still being prepared


if __name__ == "__main__":
    main()
