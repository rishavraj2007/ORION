"""The small floating circle that stays in a corner while you work."""
from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from ui.orb import Orb

SIZE = 150


class MiniOrb(Orb):
    """Click to talk, drag to move, double-click to open ORION, right-click for the menu."""
    opened = Signal()
    moved = Signal()
    menu = Signal(QPoint)

    def __init__(self):
        super().__init__()
        self.setMinimumSize(SIZE, SIZE)
        self.setFocusPolicy(Qt.NoFocus)
        self.grabbed = None
        self.dragging = False
        # Wait a moment before treating a click as "talk", in case it is a double-click
        self.single = QTimer(self, singleShot=True, interval=QApplication.doubleClickInterval(),
                             timeout=self.clicked.emit)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.grabbed = event.globalPosition().toPoint() - self.window().pos()
            self.dragging = False
        elif event.button() == Qt.RightButton:
            self.menu.emit(event.globalPosition().toPoint())

    def mouseMoveEvent(self, event):
        if self.grabbed is None:
            return
        target = event.globalPosition().toPoint() - self.grabbed
        if self.dragging or (target - self.window().pos()).manhattanLength() > 6:
            self.dragging = True
            self.window().move(target)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.grabbed is not None:
            self.grabbed = None
            if self.dragging:
                self.moved.emit()
            else:
                self.single.start()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.single.stop()
            self.grabbed = None
            self.opened.emit()


class MiniWindow(QWidget):
    def __init__(self, settings):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint |
                         Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
        self.settings = settings
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFixedSize(SIZE, SIZE)
        self.setWindowTitle("ORION")
        self.orb = MiniOrb()
        self.orb.moved.connect(lambda: settings.set("small_place", [self.x(), self.y()]))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.orb)

    def place(self):
        """Go back to where you left it, or the bottom right corner."""
        spot = self.settings.get("small_place")
        if spot:
            middle = QPoint(spot[0] + SIZE // 2, spot[1] + SIZE // 2)
            if any(s.availableGeometry().contains(middle) for s in QGuiApplication.screens()):
                self.move(*spot)
                return
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.move(area.right() - SIZE - 12, area.bottom() - SIZE - 12)
