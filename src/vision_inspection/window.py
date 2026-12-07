"""검사 화면. 카메라/저장 로직은 다른 파일에 있고, 여기서는 화면만 다룬다."""
from __future__ import annotations

import logging
import time
from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import QObject, Qt, QThread, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from vision_inspection.judge import ProductJudge, overall
from vision_inspection.multi_camera import FACES, CameraSet, save_set
from vision_inspection.records import read_record, write_record

log = logging.getLogger(__name__)
FACE_NAMES = {"front": "앞", "back": "뒤", "left": "왼쪽", "right": "오른쪽", "top": "위"}


class CaptureWorker(QObject):
    """카메라 촬영과 저장을 화면과 다른 스레드에서 한다. (촬영 중 화면이 멈추지 않게)"""

    done = Signal(dict, dict, str, dict)  # 프레임, 오류, 저장 폴더, 면별 AI 결과

    def __init__(self, cams: CameraSet, data_dir: Path, product: str,
                 judge: ProductJudge | None) -> None:
        super().__init__()
        self.cams = cams
        self.data_dir = data_dir
        self.product = product
        self.judge = judge

    def run(self) -> None:
        """5면을 찍고 저장하고 AI 로 판정한 뒤 결과를 화면에 알린다."""
        frames, errors = self.cams.capture()
        stamp = time.strftime("%Y%m%d_%H%M%S")
        save_set(frames, self.data_dir, stamp)
        ai = self.judge.judge(self.product, frames) if self.judge else {}
        self.done.emit(frames, errors, str(self.data_dir / stamp), ai)


def to_pixmap(frame: np.ndarray, width: int) -> QPixmap:
    """OpenCV 프레임(BGR)을 화면에 그릴 수 있는 그림으로 바꾼다."""
    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    h, w, _ = rgb.shape
    img = QImage(rgb.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()
    return QPixmap.fromImage(img).scaledToWidth(width, Qt.TransformationMode.SmoothTransformation)


class MainWindow(QMainWindow):
    """제품 선택 → 검사 시작 → 5면 표시 → 사람이 OK/NG 확인."""

    def __init__(self, cams: CameraSet, data_dir: Path, products: list[str],
                 defect_types: list[str], db=None, judge: ProductJudge | None = None) -> None:
        super().__init__()
        self.setWindowTitle("단자대 외관 검사")
        self.cams, self.data_dir, self.db, self.judge = cams, data_dir, db, judge
        self.ai: dict = {}
        self.errors: dict[str, str] = {}
        self.folder: Path | None = None
        self._thread: QThread | None = None

        self.product = QComboBox()
        self.product.setEditable(True)  # 목록에서 고르거나, 데이터 수집 때는 직접 입력
        self.product.addItems(products)
        self.start_btn = QPushButton("검사 시작")
        self.status = QLabel("제품을 고르고 [검사 시작]을 누르세요.")

        top = QHBoxLayout()
        top.addWidget(QLabel("제품"))
        top.addWidget(self.product, 1)
        top.addWidget(self.start_btn)

        grid = QGridLayout()
        self.views: dict[str, QLabel] = {}
        for i, face in enumerate(FACES):
            box = QLabel(FACE_NAMES[face])
            box.setAlignment(Qt.AlignmentFlag.AlignCenter)
            box.setMinimumSize(320, 240)
            box.setStyleSheet("background:#222;color:#aaa;")
            self.views[face] = box
            grid.addWidget(box, i // 3, i % 3)

        self.ok_btn = QPushButton("OK")
        self.ng_btn = QPushButton("NG")
        self.defects = [QCheckBox(d) for d in defect_types]
        bottom = QHBoxLayout()
        bottom.addWidget(self.ok_btn)
        bottom.addWidget(self.ng_btn)
        for c in self.defects:
            bottom.addWidget(c)
        self._set_judge_enabled(False)

        root = QVBoxLayout()
        root.addLayout(top)
        root.addLayout(grid)
        root.addWidget(self.status)
        root.addLayout(bottom)
        central = QWidget()
        central.setLayout(root)
        self.setCentralWidget(central)

        self.start_btn.clicked.connect(self.start_inspection)
        self.ok_btn.clicked.connect(lambda: self.judge_result("OK"))
        self.ng_btn.clicked.connect(lambda: self.judge_result("NG"))

    def _set_judge_enabled(self, on: bool) -> None:
        for w in (self.ok_btn, self.ng_btn, *self.defects):
            w.setEnabled(on)

    def start_inspection(self) -> None:
        """검사 시작 버튼: 다른 스레드에서 촬영을 시작한다."""
        if not self.product.currentText().strip():
            self.status.setText("제품을 먼저 고르거나 입력하세요.")
            return
        self.start_btn.setEnabled(False)
        self._set_judge_enabled(False)
        self.status.setText("촬영 중...")
        self._t0 = time.perf_counter()
        self._thread = QThread()
        self._worker = CaptureWorker(
            self.cams, self.data_dir, self.product.currentText().strip(), self.judge)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.done.connect(self.on_captured)
        self._worker.done.connect(self._thread.quit)
        self._thread.start()

    def on_captured(self, frames: dict, errors: dict, folder: str, ai: dict | None = None) -> None:
        """촬영이 끝나면 5면과 AI 결과를 보여 주고 사람의 판정을 기다린다."""
        self.errors, self.folder, self.ai = errors, Path(folder), ai or {}
        for face, view in self.views.items():
            color = {"OK": "#2e7d32", "NG": "#c62828"}.get(
                self.ai[face].result if face in self.ai else "", "#222")
            view.setStyleSheet(f"background:#222;color:#aaa;border:4px solid {color};")
            if face in frames:
                view.setPixmap(to_pixmap(frames[face], 320))
            else:
                view.setPixmap(QPixmap())
                view.setText(f"{FACE_NAMES[face]}\n{errors.get(face, '실패')}")
        sec = time.perf_counter() - self._t0
        bad = f" / 실패: {', '.join(FACE_NAMES[f] for f in errors)}" if errors else ""
        self.status.setText(
            f"촬영 완료 {sec:.2f}초{bad}. {self.ai_summary()} OK 또는 NG를 눌러 확인하세요.")
        self._set_judge_enabled(True)
        self.start_btn.setEnabled(True)

    def ai_summary(self) -> str:
        """AI 결과를 한 줄로 만든다. 예: AI 판정 NG (앞 OK 117, 위 NG 193)"""
        total = overall(self.ai)
        if total is None:
            return "AI 모델 없음(사람이 판정)."
        parts = ", ".join(
            f"{FACE_NAMES[f]} {r.result} {r.score:.0f}" for f, r in self.ai.items())
        return f"AI 판정 {total} ({parts})."

    def _differs(self, human: str) -> str:
        """AI 와 사람의 판정이 다르면 알려 준다."""
        ai = overall(self.ai)
        return f" (AI는 {ai}, 사람은 {human}: 다르게 기록됨)" if ai and ai != human else ""

    def judge_result(self, result: str) -> None:
        """OK/NG 버튼: 사람의 최종 판정을 기록한다."""
        if self.folder is None:
            return
        types = [c.text() for c in self.defects if c.isChecked()]
        if result == "NG" and not types:
            self.status.setText("NG는 불량 유형을 하나 이상 체크하세요.")
            return
        write_record(
            self.folder, self.product.currentText().strip(), result, types, self.errors,
            overall(self.ai), {f: round(r.score, 2) for f, r in self.ai.items()})
        note = ""
        if self.db is not None and not self.db.save(self.folder, read_record(self.folder)):
            note = " (DB 저장 실패: 파일에는 저장됨, 나중에 다시 올립니다)"
        for c in self.defects:
            c.setChecked(False)
        self._set_judge_enabled(False)
        self.folder = None
        self.status.setText(f"{result} 기록 완료{note}{self._differs(result)}. 다음 제품을 놓고 [검사 시작]을 누르세요.")
