"""모델 탭: 이 PC에 설치된 AI 모델(제품 x 면)과 임계값을 보여 준다."""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from vision_inspection.history import load_history
from vision_inspection.model_list import list_models
from vision_inspection.tuning import (
    MIN_RECORDS,
    apply_factor,
    latest_thresholds,
    recommend,
    simulate,
    usable_rows,
)
from vision_inspection.widgets import AMBER, FACE_NAMES, GREEN, Card

HEADERS = ["제품", "면", "모델 코드", "임계값", "크기", "만든 시각", "상태"]


class ModelTab(QWidget):
    """설치된 모델 목록. 모델을 교체했을 때 코드가 바뀐 것을 확인하는 데 쓴다."""

    def __init__(self, models_dir: Path | None, capture_dir: Path | None = None,
                 judge=None) -> None:
        super().__init__()
        self.models_dir = models_dir
        self.capture_dir = capture_dir
        self.judge = judge  # 임계값을 바꾼 뒤 다시 읽게 하려고 받아 둔다
        self._tuning_base: dict[str, float] = {}
        self._tuning_product = ""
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
        lay.addWidget(self._build_tuning_card(), 1)
        self.refresh_btn.clicked.connect(self.refresh)

    def _build_tuning_card(self) -> Card:
        """임계값 조정 도우미 화면을 만든다."""
        card = Card()
        title = QLabel("임계값 조정 도우미")
        title.setObjectName("cardTitle")
        hint = QLabel("최근 30일 검사 기록에서, 임계값을 바꾸면 AI와 사람의 판정이 얼마나 달라질지 계산합니다."
                      "  (과검출 = AI는 NG, 사람은 OK  /  미검출 = AI는 OK, 사람은 NG.  추천은 미검출 1건을 과검출 5건만큼 나쁘게 보고 고릅니다.)")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        self.tune_product = QComboBox()
        self.tune_btn = QPushButton("분석")
        self.apply_btn = QPushButton("선택한 비율 적용")
        self.apply_btn.setEnabled(False)
        self.tune_info = QLabel("")
        self.tune_info.setObjectName("muted")
        self.tune_info.setWordWrap(True)
        row = QHBoxLayout()
        row.addWidget(QLabel("제품"))
        row.addWidget(self.tune_product, 1)
        row.addWidget(self.tune_btn)
        row.addWidget(self.apply_btn)
        self.tune_table = QTableWidget(0, 5)
        self.tune_table.setHorizontalHeaderLabels(["임계값 비율", "과검출", "미검출", "오판 합계", "비고"])
        self.tune_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tune_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tune_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tune_table.verticalHeader().setVisible(False)
        self.tune_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 10, 14, 12)
        lay.addWidget(title)
        lay.addWidget(hint)
        lay.addLayout(row)
        lay.addWidget(self.tune_info)
        lay.addWidget(self.tune_table, 1)
        self.tune_btn.clicked.connect(self.analyze)
        self.apply_btn.clicked.connect(self.apply_selected)
        self.tune_table.itemSelectionChanged.connect(
            lambda: self.apply_btn.setEnabled(bool(self.tune_table.selectedItems())))
        return card

    def analyze(self) -> None:
        """고른 제품의 최근 30일 기록으로 비율별 결과를 계산해 보여 준다."""
        self.tune_table.setRowCount(0)
        self.apply_btn.setEnabled(False)
        product = self.tune_product.currentText()
        if self.capture_dir is None or not product:
            self.tune_info.setText("분석할 제품이 없습니다.")
            return
        today = date.today()
        rows = usable_rows(load_history(self.capture_dir, today - timedelta(days=30), today,
                                        limit=100000), product)
        if not rows:
            self.tune_info.setText("분석에 쓸 기록이 없습니다. (사람 판정과 AI 점수, 모델 정보가 함께 있는 기록이 필요합니다.)")
            return
        results = simulate(rows)
        best = recommend(results)
        ok = sum(1 for r in rows if r["human"] == "OK")
        warn = f"  ※ 기록이 {MIN_RECORDS}건보다 적어서 참고용으로만 보세요." if len(rows) < MIN_RECORDS else ""
        if ok in (0, len(rows)):
            warn += "  ※ OK 또는 NG 한쪽만 있어서 비교가 어렵습니다."
        self.tune_info.setText(f"분석에 쓴 기록 {len(rows)}건 (OK {ok}건, NG {len(rows) - ok}건).{warn}")
        self._tuning_base = latest_thresholds(rows)
        self._tuning_product = product
        self.tune_table.setRowCount(len(results))
        for i, r in enumerate(results):
            note = ("현재 " if r["factor"] == 1.0 else "") + ("추천" if r["factor"] == best else "")
            for c, text in enumerate([f"x {r['factor']:.1f}", str(r["false_alarm"]),
                                      str(r["missed"]), str(r["wrong"]), note.strip()]):
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if r["factor"] == best:
                    item.setForeground(QColor(GREEN))
                self.tune_table.setItem(i, c, item)

    def apply_selected(self, confirm: bool = True) -> int:
        """선택한 비율을 제품의 모든 면 임계값에 적용한다. 바꾼 면의 수를 돌려준다."""
        if self.models_dir is None or not self.tune_table.selectedItems():
            return 0
        factor = float(self.tune_table.item(self.tune_table.currentRow(), 0).text().lstrip("x "))
        if confirm and QMessageBox.question(
                self, "임계값 적용",
                f"{self._tuning_product} 제품의 모든 면 임계값을 기록 당시 값의 x {factor:.1f}배로 바꿉니다.\n"
                "(바꾸기 전 값은 threshold.json.bak 로 남습니다.)\n\n적용할까요?",
        ) != QMessageBox.StandardButton.Yes:
            return 0
        n = apply_factor(self.models_dir, self._tuning_product, self._tuning_base, factor)
        if self.judge is not None:
            self.judge.reload()
        self.refresh()
        self.tune_info.setText(f"{n}개 면의 임계값을 x {factor:.1f}배로 바꿨습니다. 다음 검사부터 적용됩니다.")
        return n

    def refresh(self) -> None:
        """모델 폴더를 다시 훑어서 표를 채운다."""
        if self.models_dir is None or not self.models_dir.exists():
            self.table.setRowCount(0)
            self.info.setText("모델 폴더가 없습니다. 설정의 paths.models 를 확인하세요.")
            return
        rows = list_models(self.models_dir)
        current = self.tune_product.currentText()
        self.tune_product.clear()
        self.tune_product.addItems(sorted({r["product"] for r in rows}))
        if current:
            self.tune_product.setCurrentText(current)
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
