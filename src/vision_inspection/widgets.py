"""검사 화면의 부품들과 어두운 대시보드 스타일. 카메라/DB 로직은 여기에 없다."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

FACE_NAMES = {"front": "앞", "back": "뒤", "left": "왼쪽", "right": "오른쪽", "top": "위"}

GREEN, RED, BLUE, AMBER = "#22c55e", "#ef4444", "#3b82f6", "#f59e0b"

STYLE = """
* { font-family: "Malgun Gothic", "Segoe UI"; font-size: 10.5pt; color: #e6e9ef; }
QMainWindow, QWidget#root { background: #0f1115; }
QDialog { background: #14171c; }
QToolTip { background: #1a1d23; color: #e6e9ef; border: 1px solid #2b3340; }

QFrame#sidebar { background: #14171c; border: 1px solid #232831; border-radius: 14px; }
QLabel#appTitle { font-size: 14pt; font-weight: 800; }
QLabel#appSub { color: #7b8794; font-size: 9pt; }
QLabel#caption { color: #9aa5b1; font-weight: 600; }
QLabel#muted { color: #7b8794; }

Card { background: #1a1d23; border: 1px solid #262c36; border-radius: 12px; }
QLabel#cardTitle { font-weight: 700; font-size: 11pt; }

QComboBox { border: 1px solid #2f3744; border-radius: 8px; padding: 7px 10px; background: #0f1115;
            min-height: 24px; font-size: 12pt; }
QComboBox:focus { border-color: #3b82f6; }
QComboBox QAbstractItemView { background: #1a1d23; color: #e6e9ef; border: 1px solid #2f3744;
                              selection-background-color: #2b3340; }
QComboBox::drop-down { border: none; width: 26px; }

QPushButton { border: 1px solid #2f3744; border-radius: 9px; padding: 8px 16px; background: #1a1d23; }
QPushButton:disabled { color: #5b6573; background: #15181d; }
QPushButton#start { background: #2563eb; color: #fff; border: none; font-size: 13pt;
                    font-weight: 700; padding: 12px 20px; }
QPushButton#start:hover { background: #1d4ed8; }
QPushButton#start:disabled { background: #1e2f57; color: #6b7fa8; }
QPushButton#ok { background: #16a34a; color: #fff; border: none; font-size: 15pt;
                 font-weight: 800; padding: 12px 40px; }
QPushButton#ng { background: #dc2626; color: #fff; border: none; font-size: 15pt;
                 font-weight: 800; padding: 12px 40px; }
QPushButton#ok:disabled, QPushButton#ng:disabled { background: #232831; color: #5b6573; }

QCheckBox { spacing: 6px; padding: 4px 6px; }
QCheckBox:disabled { color: #5b6573; }
QCheckBox::indicator { width: 16px; height: 16px; border: 1px solid #4b5563;
                       border-radius: 4px; background: #0f1115; }
QCheckBox::indicator:checked { background: #3b82f6; border-color: #3b82f6; }

FaceCard { background: #1a1d23; border: 2px solid #262c36; border-radius: 12px; }
FaceCard[state="ok"] { border-color: #16a34a; }
FaceCard[state="ng"] { border-color: #ef4444; }
QLabel#faceTitle { font-weight: 700; font-size: 11.5pt; }
QLabel#faceImage { background: #0b0d10; border-radius: 8px; color: #6b7480; }
QLabel#faceFoot { color: #9aa5b1; }
QLabel#faceFoot[state="ok"] { color: #4ade80; font-weight: 700; }
QLabel#faceFoot[state="ng"] { color: #f87171; font-weight: 700; }

QLabel#banner { border-radius: 12px; padding: 10px 22px; font-size: 20pt; font-weight: 800;
                background: #1a1d23; border: 2px solid #262c36; color: #9aa5b1; }
QLabel#banner[state="busy"] { background: #2b2210; color: #fbbf24; border-color: #7a5a12; }
QLabel#banner[state="ok"] { background: #0f2a1a; color: #4ade80; border-color: #16a34a; }
QLabel#banner[state="ng"] { background: #2d1214; color: #f87171; border-color: #b91c1c; }
QLabel#banner[state="none"] { background: #101a33; color: #93c5fd; border-color: #2c4a8a; }

QListWidget { border: none; background: transparent; }
QListWidget::item { padding: 5px 2px; border-bottom: 1px solid #232831; }
QLabel#status { color: #9aa5b1; }

QTabWidget::pane { border: none; }
QTabBar::tab { background: #14171c; color: #9aa5b1; padding: 10px 28px; margin-right: 4px;
               border: 1px solid #232831; border-bottom: none;
               border-top-left-radius: 10px; border-top-right-radius: 10px; font-weight: 700; }
QTabBar::tab:selected { background: #1a1d23; color: #e6e9ef; border-color: #2f3744; }
QLineEdit, QDateEdit { border: 1px solid #2f3744; border-radius: 8px; padding: 7px 10px;
                       background: #0f1115; min-height: 22px; }
QLineEdit:focus, QDateEdit:focus { border-color: #3b82f6; }
QDateEdit::drop-down { border: none; width: 22px; }
QCalendarWidget QWidget { background: #1a1d23; color: #e6e9ef; }
QTableWidget { background: #14171c; alternate-background-color: #181b21; border: 1px solid #232831;
               border-radius: 10px; gridline-color: #232831; selection-background-color: #25406e; }
QTableWidget::item { padding: 6px 8px; }
QTableWidget::item:selected { background: #25406e; color: #ffffff; }
QHeaderView::section { background: #1a1d23; color: #9aa5b1; border: none;
                       border-bottom: 1px solid #2f3744; padding: 8px; font-weight: 700; }
QScrollBar:vertical { background: #14171c; width: 10px; }
QScrollBar::handle:vertical { background: #2f3744; border-radius: 5px; min-height: 24px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
QLabel#bigVal[state="ok"] { color: #4ade80; }
QLabel#bigVal[state="ng"] { color: #f87171; }
"""


def repolish(widget: QWidget) -> None:
    """속성(state) 값이 바뀐 뒤 스타일을 다시 적용한다."""
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def to_qimage(frame: np.ndarray) -> QImage:
    """OpenCV 프레임(BGR)을 Qt 이미지로 바꾼다. 화면 스레드가 아닌 곳에서 해도 안전하다."""
    frame = np.ascontiguousarray(frame)
    h, w, _ = frame.shape
    # BGR888 은 OpenCV 의 색 순서와 같아서 색 변환 없이 복사만 하면 된다
    return QImage(frame.data, w, h, 3 * w, QImage.Format.Format_BGR888).copy()


def to_pixmap(frame: np.ndarray) -> QPixmap:
    """OpenCV 프레임(BGR)을 화면에 그릴 수 있는 그림으로 바꾼다."""
    return QPixmap.fromImage(to_qimage(frame))


class Card(QFrame):
    """둥근 모서리의 어두운 카드. 스타일 선택자로 쓰려고 따로 만든 이름이다."""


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
        self.image.setMinimumSize(200, 130)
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
        dot = GREEN if connected else RED
        text = "연결됨" if connected else (note or "끊김")
        self.title.setText(
            f'<span style="color:{dot}">●</span> {self.name}'
            f' <span style="color:#7b8794;font-weight:400;font-size:9pt">{text}</span>')

    def set_frame(self, frame: np.ndarray) -> None:
        """사진을 카드 크기에 맞춰 보여 준다."""
        self.set_image(to_qimage(frame))

    def set_image(self, image: QImage) -> None:
        """이미 Qt 이미지로 바뀐 사진을 보여 준다. (미리보기는 변환을 다른 스레드에서 미리 해 둔다)"""
        self._pix = QPixmap.fromImage(image)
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

    def set_quality(self, issue: str | None) -> None:
        """사진 품질 문제(어두움, 흐림 등)를 아래 줄에 노란 글씨로 보여 준다. None 이면 지운다."""
        self.set_result(None)
        if issue:
            self.foot.setText(f'<span style="color:{AMBER}">⚠ {issue}</span>')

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
    """오른쪽 위의 큰 결과 표시: 대기 / 촬영 중 / AI 판정 OK·NG."""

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


class Donut(QWidget):
    """OK/NG 비율을 보여 주는 도넛 차트. 가운데에 전체 건수를 적는다."""

    def __init__(self, size: int = 104) -> None:
        super().__init__()
        self.ok = self.ng = 0
        self.setFixedSize(size, size)

    def set_counts(self, ok: int, ng: int) -> None:
        """OK, NG 건수를 넣고 다시 그린다."""
        self.ok, self.ng = ok, ng
        self.update()

    def paintEvent(self, event) -> None:
        """회색 바탕 고리 위에 OK(초록), NG(빨강) 호를 그린다."""
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        width = 13
        rect = QRectF(width / 2 + 2, width / 2 + 2,
                      self.width() - width - 4, self.height() - width - 4)
        pen = QPen(QColor("#2a303b"), width)
        p.setPen(pen)
        p.drawEllipse(rect)
        total = self.ok + self.ng
        if total:
            start = 90 * 16  # 12시 방향에서 시계 방향으로
            ok_span = -round(360 * 16 * self.ok / total)
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            if self.ok:
                pen.setColor(QColor(GREEN))
                p.setPen(pen)
                p.drawArc(rect, start, ok_span)
            if self.ng:
                pen.setColor(QColor(RED))
                p.setPen(pen)
                p.drawArc(rect, start + ok_span, -round(360 * 16 * self.ng / total))
        p.setPen(QColor("#e6e9ef"))
        font = QFont(self.font())
        font.setPointSizeF(15)
        font.setBold(True)
        p.setFont(font)
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, str(total))


class DonutCard(Card):
    """제목 + 도넛 + OK/NG 범례. '오늘 검사', '이번 달 검사'에 쓴다."""

    def __init__(self, title: str) -> None:
        super().__init__()
        head = QLabel(title)
        head.setObjectName("cardTitle")
        self.donut = Donut()
        self.ok_label = QLabel("OK 0건")
        self.ng_label = QLabel("NG 0건")
        self.diff_label = QLabel("")
        self.diff_label.setObjectName("muted")
        legend = QVBoxLayout()
        legend.addStretch(1)
        legend.addWidget(self.ok_label)
        legend.addWidget(self.ng_label)
        legend.addWidget(self.diff_label)
        legend.addStretch(1)
        row = QHBoxLayout()
        row.addWidget(self.donut)
        row.addSpacing(8)
        row.addLayout(legend, 1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 12)
        lay.addWidget(head)
        lay.addLayout(row)

    def update_stats(self, summary: dict) -> None:
        """records 의 집계 결과를 반영한다."""
        ok, ng, total = summary["ok"], summary["ng"], summary["total"]
        pct = (lambda n: f" ({round(100 * n / total)}%)") if total else (lambda n: "")
        self.donut.set_counts(ok, ng)
        self.ok_label.setText(f'<span style="color:{GREEN}">●</span> OK {ok}건{pct(ok)}')
        self.ng_label.setText(f'<span style="color:{RED}">●</span> NG {ng}건{pct(ng)}')
        mismatch = summary["mismatch"]
        self.diff_label.setText(f"AI와 다름 {mismatch}건" if mismatch else "")


class DeviceCard(Card):
    """카메라 5대의 연결 상태 목록."""

    def __init__(self, faces: tuple[str, ...]) -> None:
        super().__init__()
        head = QLabel("카메라 상태")
        head.setObjectName("cardTitle")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 12)
        lay.setSpacing(4)
        lay.addWidget(head)
        self.rows: dict[str, QLabel] = {}
        for face in faces:
            label = QLabel()
            lay.addWidget(label)
            self.rows[face] = label
            self.set_state(face, None)

    def set_state(self, face: str, connected: bool | None) -> None:
        """connected: True 연결됨, False 끊김, None 확인 전."""
        color, text = {True: (GREEN, "연결됨"), False: (RED, "끊김"),
                       None: ("#5b6573", "확인 중")}[connected]
        self.rows[face].setText(
            f'<span style="color:{color}">●</span> {FACE_NAMES[face]} 카메라'
            f' <span style="color:#7b8794">  {text}</span>')


class LastCard(Card):
    """마지막 검사 결과(제품, 결과, 시각)."""

    def __init__(self) -> None:
        super().__init__()
        head = QLabel("마지막 검사")
        head.setObjectName("cardTitle")
        self.product = QLabel("-")
        self.result = QLabel("-")
        self.result.setObjectName("bigVal")
        font = self.result.font()
        font.setPointSizeF(18)
        font.setBold(True)
        self.result.setFont(font)
        self.when = QLabel("")
        self.when.setObjectName("muted")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 12)
        lay.setSpacing(2)
        lay.addWidget(head)
        lay.addWidget(self.result)
        lay.addWidget(self.product)
        lay.addWidget(self.when)

    def update_last(self, recent: list[dict]) -> None:
        """최근 기록 목록의 맨 앞(가장 최근) 한 건을 보여 준다."""
        if not recent:
            self.result.setText("-")
            self.product.setText("아직 검사 기록이 없습니다")
            self.when.setText("")
            self.result.setProperty("state", "none")
            repolish(self.result)
            return
        r = recent[0]
        self.result.setText(r["human"])
        self.result.setProperty("state", "ok" if r["human"] == "OK" else "ng")
        self.product.setText(r["product"] or "-")
        diff = f"  ·  AI는 {r['ai']}" if r["ai"] and r["ai"] != r["human"] else ""
        self.when.setText(f"{r['date']} {r['time']}{diff}")
        repolish(self.result)


class RecentCard(Card):
    """최근 검사 기록 목록."""

    def __init__(self) -> None:
        super().__init__()
        head = QLabel("최근 기록")
        head.setObjectName("cardTitle")
        self.list = QListWidget()
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.addWidget(head)
        lay.addWidget(self.list, 1)

    def update_recent(self, recent: list[dict]) -> None:
        """최근 기록 목록을 새로 채운다."""
        self.list.clear()
        for r in recent:
            diff = f"   (AI {r['ai']})" if r["ai"] and r["ai"] != r["human"] else ""
            self.list.addItem(f"{r['time']}   {r['product']}   {r['human']}{diff}")
