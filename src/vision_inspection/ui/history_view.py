"""화면 B: 이력 조회. 지난 검사를 찾고, 저장된 5면 이미지를 보고, 사람 판정을 고친다. (설계: docs/design/ui-wireframe.md 3장)

DB 조회는 조립하는 쪽(app.py)이 넣어 준 HistoryPort 로 한다. storage 를 import 하지 않는다.
조회는 이 화면을 연 작업자가 직접 누른 동작이라, 별도 스레드 없이 바로 실행한다. (DB 가 끊겼으면 최대 5초 뒤 오류 문구가 나온다)
"""

from __future__ import annotations

import logging
from collections.abc import Callable

import numpy as np
from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDateEdit,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from vision_inspection.domain.history import (
    MAX_ROWS,
    UNCONFIRMED,
    HistoryError,
    HistoryFilter,
    HistoryRow,
)
from vision_inspection.domain.models import NUM_FACES, Result
from vision_inspection.ui import ports
from vision_inspection.ui.theme import color, set_level
from vision_inspection.ui.widgets import VideoTile

logger = logging.getLogger(__name__)

_COLUMNS = ("시각", "제품 ID", "AI", "사람", "유형")
_RESULT_CHOICES = (("전체", ""), ("OK", Result.OK.value), ("NG", Result.NG.value), ("미확정", UNCONFIRMED))
_PANEL_WIDTH = 420


class HistoryView(QWidget):
    """이력 조회 화면."""

    def __init__(
        self,
        history: ports.HistoryPort,
        defect_types: tuple[tuple[str, str], ...],
        load_image: Callable[[str], np.ndarray | None],
        edit_blocker: Callable[[], str | None],
        parent: QWidget | None = None,
    ) -> None:
        """history 는 DB 조회 담당, defect_types 는 (코드, 이름) 목록, load_image 는 저장 이미지를 읽는 함수,
        edit_blocker 는 지금 판정 수정을 막아야 하면 그 이유를, 아니면 None 을 돌려주는 함수."""
        super().__init__(parent)
        self._history = history
        self._defect_types = defect_types
        self._load_image = load_image
        self._edit_blocker = edit_blocker
        self._rows: list[HistoryRow] = []
        self._zoom: int | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_filter_bar())

        self._message = QLabel()
        self._message.setObjectName("message")
        self._message.setWordWrap(True)
        self._message.hide()
        root.addWidget(self._message)

        body = QHBoxLayout()
        body.setContentsMargins(16, 16, 16, 16)
        body.setSpacing(16)
        body.addLayout(self._build_list(), 1)
        body.addWidget(self._build_detail())
        root.addLayout(body, 1)
        self._show_detail(None)

    # ------------------------------------------------------------------ 만들기

    def _build_filter_bar(self) -> QFrame:
        """기간, 제품 ID, 결과 조건과 조회 버튼."""
        bar = QFrame()
        bar.setObjectName("topBar")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(10)

        def label(text: str) -> QLabel:
            """조건 이름 글자."""
            widget = QLabel(text)
            widget.setProperty("role", "muted")
            return widget

        today = QDate.currentDate()
        self._from = self._date_edit(today)
        self._to = self._date_edit(today)
        self._product = QLineEdit()
        self._product.setProperty("compact", True)
        self._product.setFixedWidth(220)
        self._product.setPlaceholderText("제품 ID 일부")
        self._product.returnPressed.connect(self.search)
        self._result = QComboBox()
        for text, value in _RESULT_CHOICES:
            self._result.addItem(text, value)
        self._search_button = QPushButton("조회")
        self._search_button.setFixedWidth(88)
        self._search_button.clicked.connect(lambda: self.search())

        for widget in (label("기간"), self._from, label("~"), self._to, label("제품 ID"), self._product, label("결과"), self._result):
            layout.addWidget(widget)
        layout.addWidget(self._search_button)
        layout.addStretch(1)
        self._count = QLabel()
        self._count.setProperty("role", "muted")
        layout.addWidget(self._count)
        return bar

    @staticmethod
    def _date_edit(value: QDate) -> QDateEdit:
        """날짜 입력칸."""
        edit = QDateEdit(value)
        edit.setDisplayFormat("yyyy-MM-dd")
        edit.setCalendarPopup(True)
        return edit

    def _build_list(self) -> QVBoxLayout:
        """왼쪽: 검사 목록 표."""
        box = QVBoxLayout()
        self._table = QTableWidget(0, len(_COLUMNS))
        self._table.setHorizontalHeaderLabels(_COLUMNS)
        self._table.verticalHeader().hide()
        self._table.verticalHeader().setDefaultSectionSize(30)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setShowGrid(False)
        self._table.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        header = self._table.horizontalHeader()
        header.setStretchLastSection(True)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        for column, width in enumerate((150, 190, 56, 80)):
            self._table.setColumnWidth(column, width)
        self._table.itemSelectionChanged.connect(self._on_select)
        box.addWidget(self._table)
        return box

    def _build_detail(self) -> QFrame:
        """오른쪽: 선택한 검사의 5면 이미지와 판정 수정."""
        panel = QFrame()
        panel.setObjectName("panel")
        panel.setFixedWidth(_PANEL_WIDTH)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(16, 14, 16, 16)
        layout.setSpacing(8)

        self._detail_title = QLabel()
        self._detail_title.setProperty("role", "heading")
        layout.addWidget(self._detail_title)

        self._tile_box = QWidget()
        self._grid = QGridLayout(self._tile_box)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(6)
        self._tiles = {face: VideoTile(face) for face in range(1, NUM_FACES + 1)}
        for tile in self._tiles.values():
            tile.setMinimumSize(120, 80)
            tile.zoom_requested.connect(self._toggle_zoom)
        self._relayout()
        layout.addWidget(self._tile_box, 1)

        hint = QLabel("면을 더블클릭하면 크게 봅니다")
        hint.setProperty("role", "muted")
        layout.addWidget(hint)
        layout.addSpacing(6)

        heading = QLabel("판정 수정")
        heading.setProperty("role", "heading")
        layout.addWidget(heading)
        self._edit_result = QComboBox()
        self._edit_result.addItem("OK", Result.OK.value)
        self._edit_result.addItem("NG", Result.NG.value)
        self._edit_result.currentIndexChanged.connect(self._sync_editor)
        self._edit_defect = QComboBox()
        for code, name in self._defect_types:
            self._edit_defect.addItem(name, code)
        self._edit_note = QLineEdit()
        self._edit_note.setProperty("compact", True)
        self._edit_note.setPlaceholderText("메모")
        self._save_button = QPushButton("저장")
        self._save_button.clicked.connect(self._save)
        for widget in (self._edit_result, self._edit_defect, self._edit_note, self._save_button):
            layout.addWidget(widget)
        return panel

    # ------------------------------------------------------------------ 조회

    def refresh(self) -> None:
        """화면을 열 때 부른다. 처음이거나 조건이 그대로면 현재 조건으로 다시 조회한다."""
        self.search()

    def _filter(self) -> HistoryFilter:
        """화면에 입력된 조회 조건."""
        return HistoryFilter(
            date_from=self._from.date().toPython(),
            date_to=self._to.date().toPython(),
            product_id=self._product.text().strip(),
            result=self._result.currentData(),
        )

    def search(self, select_id: str | None = None) -> None:
        """조건대로 조회해서 표를 채운다. select_id 가 있으면 그 검사를 다시 선택한다."""
        condition = self._filter()
        if condition.date_from > condition.date_to:
            self._show_message("시작 날짜가 끝 날짜보다 늦습니다", "warn")
            return
        try:
            rows = self._history.search(condition)
        except HistoryError as exc:
            self._show_message(str(exc), "error")
            return
        self._rows = rows
        self._fill_table(rows, select_id)
        if len(rows) >= MAX_ROWS:
            self._show_message(f"{MAX_ROWS}건까지만 보여줍니다. 기간이나 조건을 좁혀 주세요", "warn")
        else:
            self._message.hide()
        self._count.setText(f"{len(rows)}건")

    def _fill_table(self, rows: list[HistoryRow], select_id: str | None) -> None:
        """표를 새로 채운다."""
        self._table.blockSignals(True)
        self._table.setRowCount(0)
        self._table.setRowCount(len(rows))
        for index, row in enumerate(rows):
            human, human_color = ("(미확정)", "warn") if row.human_result is None else (row.human_result.value, "error" if row.human_result is Result.NG else "text")
            cells = (
                (row.started_at.astimezone().strftime("%m-%d %H:%M:%S"), "text"),
                (row.product_id, "text"),
                (row.ai_result.value if row.ai_result else "-", "muted"),
                (human, human_color),
                (row.defect_name or "", "text"),
            )
            for column, (text, tone) in enumerate(cells):
                item = QTableWidgetItem(text)
                item.setForeground(color({"error": "ng"}.get(tone, tone)))
                self._table.setItem(index, column, item)
        self._table.blockSignals(False)
        target = next((i for i, r in enumerate(rows) if r.inspection_id == select_id), None)
        if target is not None:
            self._table.selectRow(target)
        else:
            self._table.clearSelection()
            self._show_detail(None)

    # ------------------------------------------------------------------ 선택한 검사

    def _selected(self) -> HistoryRow | None:
        """표에서 선택한 검사."""
        indexes = self._table.selectionModel().selectedRows()
        return self._rows[indexes[0].row()] if indexes else None

    def _on_select(self) -> None:
        """행을 고르면 오른쪽에 이미지와 현재 판정을 보여준다."""
        self._show_detail(self._selected())

    def _show_detail(self, row: HistoryRow | None) -> None:
        """오른쪽 패널을 선택한 검사에 맞게 채운다. 선택이 없으면 비운다."""
        editable = row is not None
        for widget in (self._edit_result, self._edit_defect, self._edit_note, self._save_button):
            widget.setEnabled(editable)
        if row is None:
            self._detail_title.setText("검사를 선택하세요")
            for tile in self._tiles.values():
                tile.set_image(None, "")
            self._edit_note.clear()
            return
        self._detail_title.setText(f"{row.product_id}   {row.started_at.astimezone().strftime('%m-%d %H:%M:%S')}")
        self._show_images(row)
        self._edit_result.setCurrentIndex(1 if row.human_result is Result.NG else 0)
        index = self._edit_defect.findData(row.defect_type)
        self._edit_defect.setCurrentIndex(max(index, 0))
        self._edit_note.setText(row.note or "")
        self._sync_editor()

    def _show_images(self, row: HistoryRow) -> None:
        """DB 에 적힌 경로의 이미지를 읽어 5칸에 보여준다. 못 읽으면 그 칸에 '이미지 없음'을 표시한다."""
        try:
            paths = self._history.face_paths(row.inspection_id)
        except HistoryError as exc:
            self._show_message(str(exc), "error")
            paths = {}
        for face, tile in self._tiles.items():
            image = self._load_image(paths[face]) if face in paths else None
            tile.set_image(image, "저장됨" if image is not None else "이미지 없음")

    def _sync_editor(self) -> None:
        """NG 일 때만 불량 유형을 고를 수 있게 한다."""
        self._edit_defect.setEnabled(self._edit_result.currentData() == Result.NG.value and self._save_button.isEnabled())

    def _save(self) -> None:
        """수정한 판정을 DB 에 저장한다. 전송 대기 기록이 있으면 막는다. (대기 중인 옛 기록이 나중에 덮어쓸 수 있으므로)"""
        row = self._selected()
        if row is None:
            return
        reason = self._edit_blocker()
        if reason:
            self._show_message(reason, "warn")
            return
        result = Result(self._edit_result.currentData())
        defect = self._edit_defect.currentData() if result is Result.NG else None
        try:
            self._history.update_review(row.inspection_id, result, defect, self._edit_note.text())
        except HistoryError as exc:
            self._show_message(str(exc), "error")
            return
        self._show_message(f"{row.product_id} 판정을 {result.value} 로 저장했습니다", "ok")
        self.search(select_id=row.inspection_id)

    # ------------------------------------------------------------------ 확대, 안내

    def _relayout(self) -> None:
        """5면 격자 배치. 확대 중이면 한 면이 전체를 차지한다."""
        while self._grid.count():
            self._grid.takeAt(0)
        for tile in self._tiles.values():
            tile.setVisible(False)
        if self._zoom is not None:
            self._grid.addWidget(self._tiles[self._zoom], 0, 0, 3, 2)
            self._tiles[self._zoom].setVisible(True)
        else:
            for face, tile in self._tiles.items():
                self._grid.addWidget(tile, (face - 1) // 2, (face - 1) % 2)
                tile.setVisible(True)
        for index in range(2):
            self._grid.setColumnStretch(index, 1)
        for index in range(3):
            self._grid.setRowStretch(index, 1)

    def _toggle_zoom(self, face: int) -> None:
        """면을 확대하거나 되돌린다."""
        self._zoom = None if self._zoom == face else face
        self._relayout()

    def _show_message(self, text: str, level: str) -> None:
        """조건 줄 아래에 안내 문구를 보여준다."""
        self._message.setText(text)
        set_level(self._message, {"warn": "warn", "error": "error", "ok": "ok"}.get(level, "muted"))
        self._message.show()
