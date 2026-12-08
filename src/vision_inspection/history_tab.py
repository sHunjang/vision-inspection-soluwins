"""이력 조회 탭: 조건으로 기록을 찾고, 한 건을 고르면 그때의 5면 사진을 보여 준다."""
from __future__ import annotations

from datetime import date
from pathlib import Path

from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from vision_inspection.history import (
    MAX_ROWS,
    defect_stats,
    export_csv,
    face_images,
    load_history,
)
from vision_inspection.multi_camera import FACES
from vision_inspection.widgets import FACE_NAMES, GREEN, RED, Card

HEADERS = ["검사 시각", "제품", "AI", "사람", "불량 유형", "비고"]


class HistoryTab(QWidget):
    """기간, 제품, 결과로 지난 검사를 찾아 보는 화면."""

    def __init__(self, capture_dir: Path) -> None:
        super().__init__()
        self.capture_dir = capture_dir
        self.rows: list[dict] = []

        today = date.today()
        self.start = QDateEdit(QDate(today.year, today.month, today.day).addDays(-6))
        self.end = QDateEdit(QDate(today.year, today.month, today.day))
        for d in (self.start, self.end):
            d.setCalendarPopup(True)
            d.setDisplayFormat("yyyy-MM-dd")
        self.product = QLineEdit()
        self.product.setPlaceholderText("제품명 (일부만 입력해도 됨)")
        self.result = QComboBox()
        self.result.addItems(["전체", "OK", "NG"])
        self.mismatch = QCheckBox("AI와 다른 것만")
        self.search_btn = QPushButton("조회")
        self.search_btn.setObjectName("start")
        self.csv_btn = QPushButton("CSV 저장")
        self.csv_btn.setToolTip("지금 목록에 나온 기록을 엑셀에서 열 수 있는 CSV 파일로 저장합니다")
        self.stats = QLabel("")
        self.stats.setObjectName("muted")
        self.count = QLabel("")
        self.count.setObjectName("muted")

        bar = Card()
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(14, 10, 14, 10)
        for text, w in (("기간", self.start), ("~", self.end), ("제품", self.product),
                        ("결과", self.result)):
            label = QLabel(text)
            label.setObjectName("caption")
            bl.addWidget(label)
            bl.addWidget(w, 1 if w is self.product else 0)
        bl.addWidget(self.mismatch)
        bl.addStretch(1)
        bl.addWidget(self.count)
        bl.addWidget(self.csv_btn)
        bl.addWidget(self.search_btn)

        self.table = QTableWidget(0, len(HEADERS))
        self.table.setHorizontalHeaderLabels(HEADERS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        header.setStretchLastSection(True)

        # 선택한 한 건의 면별 사진
        self.detail_title = QLabel("목록에서 한 건을 선택하면 그때의 사진이 나옵니다.")
        self.detail_title.setObjectName("cardTitle")
        self.thumbs: dict[str, QLabel] = {}
        row = QHBoxLayout()
        row.setSpacing(8)
        for face in FACES:
            img = QLabel(FACE_NAMES[face])
            img.setObjectName("faceImage")
            img.setAlignment(Qt.AlignmentFlag.AlignCenter)
            img.setMinimumSize(180, 150)
            self.thumbs[face] = img
            row.addWidget(img, 1)
            img.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        detail = Card()
        dl = QVBoxLayout(detail)
        dl.setContentsMargins(14, 10, 14, 12)
        dl.addWidget(self.detail_title)
        dl.addLayout(row)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 14)
        lay.setSpacing(10)
        lay.addWidget(bar)
        lay.addWidget(self.stats)
        lay.addWidget(self.table, 3)
        lay.addWidget(detail, 2)

        self.search_btn.clicked.connect(self.refresh)
        self.csv_btn.clicked.connect(self.save_csv)
        self.table.itemSelectionChanged.connect(self.show_selected)

    def refresh(self) -> None:
        """조건대로 다시 찾아서 표를 채운다. 선택해 둔 기록이 결과에 아직 있으면 선택을 유지한다."""
        keep = self._selected_folder()
        s, e = self.start.date(), self.end.date()
        rows = load_history(
            self.capture_dir, date(s.year(), s.month(), s.day()), date(e.year(), e.month(), e.day()),
            self.product.text().strip(),
            self.result.currentText() if self.result.currentIndex() > 0 else "",
            self.mismatch.isChecked(),
        )
        self.rows = rows
        self.table.blockSignals(True)  # 채우는 동안 '선택 바뀜' 신호가 여러 번 나가지 않게 한다
        self.table.clearSelection()
        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            note = ", ".join(f"{FACE_NAMES.get(f, f)} 카메라 오류" for f in r["errors"])
            diff = bool(r["ai"] and r["ai"] != r["human"])
            cells = [r["time"], r["product"], r["ai"] or "-", r["human"] or "-",
                     ", ".join(r["defects"]), note]
            for c, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if c in (2, 3) and text in ("OK", "NG"):
                    item.setForeground(QColor(GREEN if text == "OK" else RED))
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if diff and c in (2, 3):
                    item.setToolTip("AI와 사람의 판정이 다릅니다")
                self.table.setItem(i, c, item)
        more = f" (최근 {MAX_ROWS}건까지만 표시)" if len(rows) >= MAX_ROWS else ""
        self.count.setText(f"{len(rows)}건{more}")
        top = defect_stats(rows)[:6]
        self.stats.setText("불량 유형  " + "   ·   ".join(f"{k} {n}건" for k, n in top)
                           if top else "")
        self.table.setCurrentCell(-1, -1)  # 일단 아무것도 선택하지 않은 상태로 만든다
        self.table.clearSelection()
        for i, r in enumerate(rows):
            if keep is not None and r["folder"] == keep:
                self.table.selectRow(i)
                break
        self.table.blockSignals(False)
        self.show_selected()

    def export_to(self, path: Path) -> int:
        """지금 목록의 기록을 path 에 CSV 로 저장한다. 저장한 건수를 돌려준다."""
        return export_csv(self.rows, path)

    def save_csv(self) -> None:
        """CSV 저장 버튼: 저장할 위치를 물어보고 저장한다."""
        if not self.rows:
            self.count.setText("저장할 기록이 없습니다")
            return
        name = f"검사이력_{date.today():%Y%m%d}.csv"
        path, _ = QFileDialog.getSaveFileName(self, "CSV로 저장", name, "CSV 파일 (*.csv)")
        if path:
            n = self.export_to(Path(path))
            self.count.setText(f"{n}건을 CSV로 저장했습니다")

    def _selected_folder(self) -> Path | None:
        """지금 선택된 기록의 폴더. 선택이 없으면 None."""
        idx = self.table.currentRow() if self.table.selectedItems() else -1
        return self.rows[idx]["folder"] if 0 <= idx < len(self.rows) else None

    def show_selected(self) -> None:
        """선택한 행의 면별 사진을 아래에 보여 준다. 선택이 없으면 비운다."""
        idx = self.table.currentRow() if self.table.selectedItems() else -1
        if idx < 0 or idx >= len(self.rows):
            self.detail_title.setText("목록에서 한 건을 선택하면 그때의 사진이 나옵니다.")
            for face, label in self.thumbs.items():
                label.setPixmap(QPixmap())
                label.setText(FACE_NAMES[face])
            return
        r = self.rows[idx]
        diff = f"  ·  AI {r['ai']} → 사람 {r['human']}" if r["ai"] and r["ai"] != r["human"] else ""
        self.detail_title.setText(f"{r['time']}  ·  {r['product']}  ·  {r['human']}{diff}")
        images = face_images(r["folder"], FACES)
        for face, label in self.thumbs.items():
            if face not in images:
                label.setPixmap(QPixmap())
                label.setText(f"{FACE_NAMES[face]}\n사진 없음")
                continue
            path, heat = images[face]
            pix = QPixmap()
            pix.loadFromData(path.read_bytes())  # 한글 경로도 읽히도록 바이트로 읽는다
            label.setPixmap(pix.scaled(label.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                       Qt.TransformationMode.SmoothTransformation))
            score = r["scores"].get(face)
            model = r["models"].get(face, {})
            label.setToolTip(
                f"{FACE_NAMES[face]}" + (f" · 점수 {score:.0f}" if score else "")
                + (f" (임계값 {model['threshold']:.0f}, 모델 {model['version']})" if model else "")
                + (" · 이상 위치 표시" if heat else ""))
