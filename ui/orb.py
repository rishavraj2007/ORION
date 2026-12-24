"""The living circle in the middle of the window."""
import math
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

#            main colour  second      roam  speed  ripple
STATES = {
    "off":       ("#4FCDE9", "#084176", 0,    0.30, 0.008),
    "standby":   ("#49DBFF", "#085887", 3,    0.38, 0.012),
    "listening": ("#64FFE4", "#007B94", 14,   0.75, 0.024),
    "thinking":  ("#B497FF", "#4B3ACE", 9,    1.35, 0.018),
    "speaking":  ("#99F6FF", "#008FD3", 12,   0.85, 0.024),
}


def blend(a, b, amount):
    return a + (b - a) * amount


class Orb(QWidget):
    clicked = Signal()

    def __init__(self):
        super().__init__()
        self.setMinimumSize(260, 260)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("Talk to ORION")
        self.state = "off"
        self.target_level = self.level = 0.0
        self.phase = self.orbit = 0.0
        main, second, self.roam, self.speed, self.ripple = STATES["off"]
        self.main = list(QColor(main).getRgbF()[:3])
        self.second = list(QColor(second).getRgbF()[:3])
        self.before = time.monotonic()
        self.timer = QTimer(self, interval=16, timeout=self.advance)
        self.timer.start()
        self.timer.setInterval(40)

    def set_state(self, state):
        self.state = state
        # Fewer frames while resting, to save battery
        self.timer.setInterval(40 if state in ("off", "standby") else 16)
        if state not in ("listening", "speaking"):
            self.target_level = 0.0

    def set_level(self, level):
        self.target_level = level

    def advance(self):
        now = time.monotonic()
        step, self.before = min(now - self.before, 0.1), now
        if not self.isVisible():
            return
        main, second, roam, speed, ripple = STATES[self.state]
        ease = 1 - math.exp(-step * 5)
        self.main = [blend(a, b, ease) for a, b in zip(self.main, QColor(main).getRgbF()[:3])]
        self.second = [blend(a, b, ease) for a, b in zip(self.second, QColor(second).getRgbF()[:3])]
        self.roam = blend(self.roam, roam, ease)
        self.speed = blend(self.speed, speed, ease)
        self.ripple = blend(self.ripple, ripple, ease)
        # Jump up quickly with a sound, settle slowly after it
        pace = 22 if self.target_level > self.level else 7
        self.level = blend(self.level, self.target_level, 1 - math.exp(-step * pace))
        self.phase += step * self.speed * 2
        self.orbit += step * self.speed * 1.5
        self.update()

    def colour(self, values, alpha):
        return QColor.fromRgbF(*[min(1, max(0, v)) for v in values], min(1, max(0, alpha)))

    def wave(self, centre, radius, amount, offset):
        path = QPainterPath()
        for i in range(121):
            a = i / 120 * math.tau
            bump = (math.sin(3 * a + self.phase + offset) +
                    0.6 * math.sin(5 * a - self.phase * 1.3 + offset * 2) +
                    0.35 * math.sin(2 * a + self.phase * 0.7 - offset))
            r = radius * (1 + amount * bump)
            point = QPointF(centre.x() + r * math.cos(a), centre.y() + r * math.sin(a))
            path.lineTo(point) if i else path.moveTo(point)
        path.closeSubpath()
        return path

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        size = min(self.width(), self.height())
        base = size * 0.235
        # The whole circle roams gently around the middle
        centre = QPointF(
            self.width() / 2 + self.roam * size / 360 * math.sin(self.phase * 0.55),
            self.height() / 2 + self.roam * size / 360 * math.sin(self.phase * 0.83 + 1) * 0.8)
        breath = 1 + 0.015 * math.sin(self.phase * 0.9)
        radius = base * (breath + self.level * 0.16)

        glow = QRadialGradient(centre, radius * 1.68)
        glow.setColorAt(0.45, self.colour(self.main, 0.20 + self.level * 0.22))
        glow.setColorAt(1, self.colour(self.main, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(glow)
        p.drawEllipse(centre, radius * 1.68, radius * 1.68)

        # Fixed instrument scale surrounding the voice waveform.
        p.save()
        p.translate(self.width()/2, self.height()/2)
        p.setBrush(Qt.NoBrush)
        scale = size * 0.456
        for i in range(72):
            major = i % 6 == 0
            p.setPen(QPen(self.colour(self.main, .78 if major else .30), 1.6 if major else 1))
            p.drawLine(QPointF(0, scale), QPointF(0, scale * (.93 if major else .971)))
            p.rotate(5)
        for band, direction in ((.90, 1), (.84, -1)):
            r = scale * band
            p.setPen(QPen(self.colour(self.main, .58 if direction == 1 else .32), size*.006))
            for sector in range(3):
                angle = sector*120 + direction*self.orbit*19
                p.drawArc(QRectF(-r,-r,2*r,2*r), int(angle*16), 16*(74 if direction==1 else 36))
        p.restore()

        wobble = self.ripple + self.level * 0.035
        for i, spread in enumerate((1.30, 1.19, 1.09)):
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(self.colour(self.main, 0.20 + i * 0.14), 1.4))
            p.drawPath(self.wave(centre, radius * (spread + self.level * 0.07 * (3 - i)),
                                 wobble, i * 1.9))

        light = QPointF(centre.x() + radius * 0.38 * math.cos(self.orbit * 0.6 - 2.2),
                        centre.y() + radius * 0.38 * math.sin(self.orbit * 0.6 - 2.2))
        body = QRadialGradient(centre, radius * 1.1, light)
        pale = [blend(v, 1, 0.55) for v in self.main]
        body.setColorAt(0, self.colour(pale, 1))
        body.setColorAt(0.38, self.colour(self.main, 1))
        body.setColorAt(1, self.colour(self.second, 1))
        p.setPen(Qt.NoPen)
        p.setBrush(body)
        p.drawPath(self.wave(centre, radius, wobble * 0.16, 0.7))

        # A small circle travels around the big one, with a fading trail
        if self.roam > 4:
            show = min(1, (self.roam - 4) / 5)
            for i in range(44, -1, -1):
                a = self.orbit - i * 0.020
                r = radius * (1.42 + self.level * 0.15)
                dot = size * 0.0135 * (1 - i / 56)
                p.setBrush(self.colour(pale, show * (1 - i / 45) ** 2 * (1 if i == 0 else 0.45)))
                p.drawEllipse(QPointF(centre.x() + r * math.cos(a),
                                      centre.y() + r * math.sin(a)), dot, dot)
        if self.hasFocus() and self.property("keys"):
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor("#F4EFE4"), 2, Qt.DotLine))
            p.drawEllipse(centre, radius * 1.6, radius * 1.6)

    def mousePressEvent(self, event):
        self.setProperty("keys", False)
        if event.button() == Qt.LeftButton:
            self.clicked.emit()

    def focusInEvent(self, event):
        self.setProperty("keys", event.reason() in (Qt.TabFocusReason, Qt.BacktabFocusReason))

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Space, Qt.Key_Return):
            self.clicked.emit()
        else:
            super().keyPressEvent(event)
