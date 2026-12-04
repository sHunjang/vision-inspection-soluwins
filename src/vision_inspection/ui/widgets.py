"""화면 부품: 영상 칸, 단축키가 보이는 버튼, 카메라 상태 표시."""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QFont, QImage, QPainter, QPen
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QWidget,
)

from vision_inspection.ui import ports
from vision_inspection.ui.theme import FONT_FAMILY, MONO_FAMILY, color

_STATE_TEXT = {
    ports.CONNECTED: ("연결됨", "ok"),
    ports.CONNECTING: ("연결 중", "warn"),
    ports.DISCONNECTED: ("연결 끊김", "warn"),
    ports.STOPPED: ("중지", "muted"),
}


def to_qimage(array: np.ndarray) -> QImage | None:
    """OpenCV 방식(BGR) 이미지 배열을 QImage 로 바꾼다. 형식이 맞지 않으면 None. 복사본이라 원본 배열과 독립적이다."""
    if not isinstance(array, np.ndarray) or array.dtype != np.uint8 or array.size == 0:
        return None
    contiguous = np.ascontiguousarray(array)
    if contiguous.ndim == 2:
        height, width = contiguous.shape
        fmt = QImage.Format.Format_Grayscale8
    elif contiguous.ndim == 3 and contiguous.shape[2] == 3:
        height, width = contiguous.shape[:2]
        fmt = QImage.Format.Format_BGR888
    else:
        return None
    return QImage(contiguous.tobytes(), width, height, contiguous.strides[0], fmt).copy()


class VideoTile(QWidget):
    """면 1개의 영상 칸. 영상, 면 번호, 연결 상태를 그린다. 더블클릭하면 확대를 요청한다."""

    zoom_requested = Signal(int)

    def __init__(self, face: int, parent: QWidget | None = None) -> None:
        """face 는 면 번호(1~5)."""
        super().__init__(parent)
        self.face = face
        self._image: QImage | None = None
        self._last_array: np.ndarray | None = None  # 마지막으로 변환한 원본. 같은 프레임을 다시 변환하지 않기 위함
        self._state = ports.STOPPED
        self._frozen_note = ""  # 영상 위에 작게 표시할 문구 (예: 저장된 이미지)
        self.setMinimumSize(QSize(200, 120))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    @property
    def has_image(self) -> bool:
        """표시 중인 영상이 있는지."""
        return self._image is not None

    @property
    def state(self) -> str:
        """표시 중인 연결 상태."""
        return self._state

    def set_view(self, state: str, array: np.ndarray | None) -> None:
        """연결 상태와 영상을 바꾼다. array 가 None 이면 영상은 그대로 둔다. (끊겨도 마지막 화면을 어둡게 보여주기 위해)"""
        changed = state != self._state
        self._state = state
        if array is not None and (array is not self._last_array or self._frozen_note):
            self._image = to_qimage(array)
            self._last_array = array
            self._frozen_note = ""
            changed = True
        if changed:
            self.update()

    def set_image(self, array: np.ndarray | None, note: str = "") -> None:
        """영상을 직접 지정한다. (저장된 이미지를 보여줄 때) None 이면 비운다."""
        self._image = to_qimage(array) if array is not None else None
        self._last_array = None
        self._frozen_note = note
        self.update()

    def set_state(self, state: str) -> None:
        """연결 상태만 바꾼다."""
        if state != self._state:
            self._state = state
            self.update()

    def clear(self) -> None:
        """영상을 비운다."""
        self._image = None
        self._last_array = None
        self._frozen_note = ""
        self.update()

    def mouseDoubleClickEvent(self, event) -> None:
        """더블클릭하면 이 면의 확대를 요청한다."""
        self.zoom_requested.emit(self.face)
        super().mouseDoubleClickEvent(event)

    def paintEvent(self, _event) -> None:
        """배경, 영상(비율 유지), 테두리, 면 번호, 연결 상태를 그린다."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        rect = self.rect()
        painter.fillRect(rect, color("video"))

        connected = self._state == ports.CONNECTED
        if self._image is not None:
            inner = rect.adjusted(1, 1, -1, -1)
            size = self._image.size().scaled(inner.size(), Qt.AspectRatioMode.KeepAspectRatio)
            target = QRect(inner.x() + (inner.width() - size.width()) // 2, inner.y() + (inner.height() - size.height()) // 2, size.width(), size.height())
            painter.setOpacity(1.0 if connected or self._frozen_note else 0.3)  # 끊긴 카메라의 마지막 화면은 어둡게
            painter.drawImage(target, self._image)
            painter.setOpacity(1.0)

        painter.setPen(QPen(color("border"), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(rect.adjusted(0, 0, -1, -1))

        label_font = QFont(FONT_FAMILY, 9)
        painter.setFont(label_font)
        painter.setPen(color("muted"))
        painter.drawText(QPointF(10, 20), f"면 {self.face}")

        text, level = _STATE_TEXT.get(self._state, ("-", "muted"))
        if self._frozen_note:
            text, level = self._frozen_note, "muted"
        level_color = color({"ok": "ok", "warn": "warn", "muted": "muted"}[level])
        metrics = painter.fontMetrics()
        text_width = metrics.horizontalAdvance(text)
        painter.setPen(level_color)
        painter.drawText(QPointF(rect.width() - 10 - text_width, 20), text)
        painter.setBrush(level_color)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(rect.width() - 10 - text_width - 9, 15.5), 3.5, 3.5)

        if not connected and not self._frozen_note:
            painter.setPen(color("warn"))
            painter.setFont(QFont(FONT_FAMILY, 12))
            painter.drawText(QRectF(rect), Qt.AlignmentFlag.AlignCenter, text)
        painter.end()


class ProductEdit(QLineEdit):
    """제품 ID 입력칸. Space 는 글자로 입력하지 않고 '촬영' 단축키로 넘긴다. (제품 ID 에는 공백이 없다고 본다)"""

    def event(self, event: QEvent) -> bool:
        """Space 의 단축키 우선권을 입력칸이 가로채지 않게 한다."""
        if event.type() == QEvent.Type.ShortcutOverride and event.key() == Qt.Key.Key_Space:
            event.ignore()
            return True
        return super().event(event)


class ShortcutButton(QPushButton):
    """왼쪽에 동작 이름, 오른쪽에 단축키를 함께 보여주는 버튼."""

    def __init__(self, name: str, key: str, parent: QWidget | None = None) -> None:
        """name 은 동작 이름, key 는 화면에 표시할 단축키 글자."""
        super().__init__(parent)
        self._name = QLabel(name)
        self._name.setProperty("role", "name")
        self._key = QLabel(key)
        self._key.setProperty("role", "muted")
        self._key.setFont(QFont(MONO_FAMILY, 9))
        for label in (self._name, self._key):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 0, 14, 0)
        layout.addWidget(self._name)
        layout.addStretch(1)
        layout.addWidget(self._key)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # 포커스를 가지면 Space/Enter 가 이 버튼을 눌러 버린다

    def set_name(self, name: str) -> None:
        """동작 이름을 바꾼다."""
        self._name.setText(name)

    @property
    def name(self) -> str:
        """현재 동작 이름."""
        return self._name.text()

    def set_active(self, active: bool) -> None:
        """강조 상태(NG 선택 중 등)를 켜고 끈다."""
        if bool(self.property("active")) == active:
            return
        self.setProperty("active", active)
        self.style().unpolish(self)
        self.style().polish(self)
        self._name.style().unpolish(self._name)
        self._name.style().polish(self._name)


class CameraDots(QWidget):
    """카메라 5대의 연결 상태를 번호가 붙은 작은 점으로 보여준다."""

    def __init__(self, parent: QWidget | None = None) -> None:
        """모든 점을 '중지' 상태로 시작한다."""
        super().__init__(parent)
        self._states: dict[int, str] = {face: ports.STOPPED for face in range(1, 6)}
        self.setFixedSize(QSize(5 * 34 + 4, 22))

    def set_states(self, states: dict[int, str]) -> None:
        """면별 연결 상태를 바꾼다."""
        if states != self._states:
            self._states = {face: states.get(face, ports.STOPPED) for face in range(1, 6)}
            self.update()

    @property
    def states(self) -> dict[int, str]:
        """표시 중인 면별 상태."""
        return dict(self._states)

    def paintEvent(self, _event) -> None:
        """번호와 점을 그린다. 색만이 아니라 번호로도 구별된다."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setFont(QFont(MONO_FAMILY, 9))
        palette_name = {ports.CONNECTED: "ok", ports.CONNECTING: "warn", ports.DISCONNECTED: "ng", ports.STOPPED: "muted"}
        for index, face in enumerate(range(1, 6)):
            x = 2 + index * 34
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color(palette_name[self._states[face]]))
            painter.drawEllipse(QPointF(x + 5, 11), 4.5, 4.5)
            painter.setPen(color("text"))
            painter.drawText(QPointF(x + 14, 15), str(face))
        painter.end()
