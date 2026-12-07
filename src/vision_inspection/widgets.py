"""검사 화면의 부품들(면 카드, 결과 배너, 오늘 현황)과 스타일. 카메라/DB 로직은 여기에 없다."""
from __future__ import annotations

import cv2
import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QLabel,
    QListWidget,
    QSizePolicy,
    QVBoxLayout,
)

FACE_NAMES = {"front": "앞", "back": "뒤", "left": "왼쪽", "right": "오른쪽", "top": "위"}

STYLE = """
* { font-family: "Malgun Gothic", "Segoe UI"; font-size: 10.5pt; color: #1f2933; }
QMainWindow, QWidget#root { background: #eef1f5; }
QFrame#topbar { background: #ffffff; border: 1px solid #d9dee5; border-radius: 10px; }
QLabel#caption { color: #52606d; font-weight: 600; }
QComboBox { border: 1px solid #c3cad3; border-radius: 6px; padding: 6px 10px; background: #fff;
            min-height: 24px; font-size: 12pt; }
QComboBox:focus { border-color: #2563eb; }
QPushButton { border: 1px solid #c3cad3; border-radius: 8px; padding: 8px 16px; background: #fff; }
QPushButton:disabled { color: #a0aab5; background: #f1f3f6; }
QPushButton#start { background: #2563eb; color: #fff; border: none; font-size: 13pt;
                    font-weight: 700; padding: 10px 28px; }
QPushButton#start:hover { background: #1d4ed8; }
QPushButton#start:disabled { background: #9db8ef; color: #fff; }
QPushButton#ok { background: #16a34a; color: #fff; border: none; font-size: 15pt;
                 font-weight: 700; padding: 12px 36px; }
QPushButton#ng { background: #dc2626; color: #fff; border: none; font-size: 15pt;
                 font-weight: 700; padding: 12px 36px; }
QPushButton#ok:disabled, QPushButton#ng:disabled { background: #d5dae1; color: #fff; }
QCheckBox { spacing: 6px; padding: 4px 6px; }
QCheckBox:disabled { color: #a0aab5; }

FaceCard { background: #ffffff; border: 2px solid #d9dee5; border-radius: 10px; }
FaceCard[state="ok"] { border-color: #16a34a; }
FaceCard[state="ng"] { border-color: #dc2626; }
QLabel#faceTitle { font-weight: 700; font-size: 11.5pt; }
QLabel#faceImage { background: #1b1f24; border-radius: 6px; color: #9aa5b1; }
QLabel#faceFoot { color: #52606d; }
QLabel#faceFoot[state="ok"] { color: #15803d; font-weight: 700; }
QLabel#faceFoot[state="ng"] { color: #b91c1c; font-weight: 700; }

QLabel#banner { border-radius: 10px; padding: 10px 18px; font-size: 20pt; font-weight: 800;
                background: #ffffff; border: 1px solid #d9dee5; color: #52606d; }
QLabel#banner[state="busy"] { background: #fff7e0; color: #92600a; border-color: #f2d58b; }
QLabel#banner[state="ok"] { background: #dcfce7; color: #166534; border-color: #86efac; }
QLabel#banner[state="ng"] { background: #fee2e2; color: #991b1b; border-color: #fca5a5; }
QLabel#banner[state="none"] { background: #e8eefc; color: #1e3a8a; border-color: #b6c8f5; }

StatsCard { background: #ffffff; border: 2px solid #d9dee5; border-radius: 10px; }
QLabel#statNum { font-size: 20pt; font-weight: 800; }
QLabel#statName { color: #52606d; }
QListWidget { border: none; background: transparent; }
QLabel#status { color: #52606d; }
"""


def repolish(widget: QLabel | QFrame) -> None:
    """속성(state) 값이 바뀐 뒤 스타일을 다시 적용한다."""
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def to_pixmap(frame: np.ndarray) -> QPixmap:
    """OpenCV 프레임(BGR)을 화면에 그릴 수 있는 그림으로 바꾼다."""
    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    h, w, _ = rgb.shape
    img = QImage(rgb.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()
    return QPixmap.fromImage(img)


class FaceCard(QFrame):
    """한 면의 카드: 제목(연결 상태), 사진, AI 결과 한 줄. 테두리 색이 AI 결과를 알려 준다."""

    def __init__(self, face: str) -> None:
        super().__init__()
        self.face = face
        self.name = FACE_NAMES[face]
        self._pix: QPixmap | None = None
        self.title = QLabel(self.name)
        self.title.setObjectName("faceTitle")
        self.image = QLabel("카메라 대기 중")
        self.image.setObjectName("faceImage")
        self.image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image.setMinimumSize(240, 150)
        self.image.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.foot = QLabel(" ")
        self.foot.setObjectName("faceFoot")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.addWidget(self.title)
        lay.addWidget(self.image, 1)
        lay.addWidget(self.foot)
        self.setProperty("state", "none")

    def set_connected(self, connected: bool, note: str = "") -> None:
        """제목 옆에 카메라 연결 상태(초록/빨강 점)를 보여 준다."""
        dot = "#16a34a" if connected else "#dc2626"
        text = "연결됨" if connected else (note or "끊김")
        self.title.setText(
            f'<span style="color:{dot}">●</span> {self.name}'
            f' <span style="color:#7b8794;font-weight:400;font-size:9pt">{text}</span>')

    def set_frame(self, frame: np.ndarray) -> None:
        """사진을 카드 크기에 맞춰 보여 준다."""
        self._pix = to_pixmap(frame)
        self._rescale()

    def set_message(self, text: str) -> None:
        """사진 대신 안내 문구를 보여 준다. (카메라 실패 등)"""
        self._pix = None
        self.image.setPixmap(QPixmap())
        self.image.setText(text)

    def set_result(self, result: str | None, score: float | None = None) -> None:
        """AI 결과를 테두리 색과 아래 한 줄로 보여 준다. None 이면 지운다."""
        state = {"OK": "ok", "NG": "ng"}.get(result or "", "none")
        self.setProperty("state", state)
        self.foot.setProperty("state", state)
        self.foot.setText(" " if result is None else f"AI {result}  ·  점수 {score:.0f}")
        repolish(self)
        repolish(self.foot)

    def set_no_model(self) -> None:
        """AI 모델이 없는 면 표시."""
        self.set_result(None)
        self.foot.setText("AI 모델 없음")

    def _rescale(self) -> None:
        if self._pix is not None:
            self.image.setPixmap(self._pix.scaled(
                self.image.size(), Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation))

    def resizeEvent(self, event) -> None:
        """카드 크기가 바뀌면 사진도 다시 맞춘다."""
        super().resizeEvent(event)
        self._rescale()


class Banner(QLabel):
    """화면 위쪽의 큰 결과 표시: 대기 / 촬영 중 / AI 판정 OK·NG."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("banner")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.show_state("idle", "대기 중  ·  제품을 고르고 [검사 시작]")

    def show_state(self, state: str, text: str) -> None:
        """state: idle, busy, ok, ng, none (none = AI 모델 없음)"""
        self.setProperty("state", state)
        self.setText(text)
        repolish(self)


class StatsCard(QFrame):
    """오늘 검사 수, OK/NG, AI와 사람이 다른 건수, 최근 기록."""

    def __init__(self) -> None:
        super().__init__()
        title = QLabel("오늘 현황")
        title.setObjectName("faceTitle")
        grid = QGridLayout()
        self.nums: dict[str, QLabel] = {}
        for i, (key, name, color) in enumerate([
            ("total", "검사", "#1f2933"), ("ok", "OK", "#16a34a"),
            ("ng", "NG", "#dc2626"), ("mismatch", "AI와 다름", "#d97706"),
        ]):
            num = QLabel("0")
            num.setObjectName("statNum")
            num.setStyleSheet(f"color:{color};")
            num.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label = QLabel(name)
            label.setObjectName("statName")
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            grid.addWidget(num, 0, i)
            grid.addWidget(label, 1, i)
            self.nums[key] = num
        self.recent = QListWidget()
        self.recent.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.addWidget(title)
        lay.addLayout(grid)
        lay.addWidget(self.recent, 1)

    def update_stats(self, summary: dict) -> None:
        """records.today_summary 결과를 화면에 반영한다."""
        for key, label in self.nums.items():
            label.setText(str(summary[key]))
        self.recent.clear()
        for r in summary["recent"]:
            diff = f"   (AI {r['ai']})" if r["ai"] and r["ai"] != r["human"] else ""
            self.recent.addItem(f"{r['time']}   {r['product']}   {r['human']}{diff}")
