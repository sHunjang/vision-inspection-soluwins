"""모델 탭: 이 PC에 설치된 AI 모델(제품 x 면)과 임계값을 보여 준다."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from vision_inspection.model_list import list_models
from vision_inspection.widgets import AMBER, FACE_NAMES, Card

HEADERS = ["제품", "면", "모델 코드", "임계값", "크기", "만든 시각", "상태"]


class ModelTab(QWidget):
    """설치된 모델 목록. 모델을 교체했을 때 코드가 바뀐 것을 확인하는 데 쓴다."""

    def __init__(self, models_dir: Path | None) -> None:
        super().__init__()
        self.models_dir = models_dir
        self.info = QLabel("")
        self.info.setObjectName("muted")
        self.refresh_btn = QPushButton("새로고침")
        bar = Card()
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(14, 10, 14, 10)
        title = QLabel("설치된 AI 모델")
        title.setObjectName("cardTitle")
        bl.addWidget(title)
        bl.addWidget(self.info, 1)
        bl.addWidget(self.refresh_btn)

        self.table = QTableWidget(0, len(HEADERS))
        self.table.setHorizontalHeaderLabels(HEADERS)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 14)
        lay.setSpacing(10)
        lay.addWidget(bar)
        lay.addWidget(self.table, 1)
        self.refresh_btn.clicked.connect(self.refresh)

    def refresh(self) -> None:
        """모델 폴더를 다시 훑어서 표를 채운다."""
        if self.models_dir is None or not self.models_dir.exists():
            self.table.setRowCount(0)
            self.info.setText("모델 폴더가 없습니다. 설정의 paths.models 를 확인하세요.")
            return
        rows = list_models(self.models_dir)
        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            ready = r["threshold"] is not None
            cells = [r["product"], FACE_NAMES.get(r["face"], r["face"]), r["version"],
                     f"{r['threshold']:.1f}" if ready else "-", f"{r['size_mb']:.0f} MB",
                     r["modified"], "사용 가능" if ready else "임계값 없음 (판정 불가)"]
            for c, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if c == 6 and not ready:
                    item.setForeground(QColor(AMBER))
                if c in (2, 3, 4):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(i, c, item)
        self.info.setText(f"{len(rows)}개  ·  {self.models_dir}" if rows
                          else "설치된 모델이 없습니다. (모델 없이도 사람이 판정하는 검사는 가능합니다)")
