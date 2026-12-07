"""화면 A: 검사 화면. 5면 영상, 판정 패널, 키보드 조작. (설계: docs/design/ui-wireframe.md 2장)

이 파일은 '보여주고 입력을 받는' 일만 한다. 촬영과 저장, 기록은 InspectionService(core)가 하고,
카메라 영상과 상태는 조립하는 쪽(app.py)이 넣어 준 함수로 받는다. camera, storage 를 import 하지 않는다.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime

import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListView,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from vision_inspection.core.inspection_service import (
    InspectionError,
    InspectionService,
    ServiceEvent,
    ServiceState,
)
from vision_inspection.domain.models import NUM_FACES, Inspection, Result
from vision_inspection.ui import ports
from vision_inspection.ui.bridge import ServiceBridge
from vision_inspection.ui.theme import set_level
from vision_inspection.ui.widgets import ProductEdit, ShortcutButton, VideoTile

logger = logging.getLogger(__name__)

LIVE_INTERVAL_MS = 100  # 실시간 영상 갱신 주기 (초당 10회)
FLASH_MS = 1200  # 확정한 판정을 크게 보여주는 시간
MESSAGE_MS = 6000  # 안내 문구를 자동으로 지우는 시간 (오류는 지우지 않는다)
DEFECT_ROW_HEIGHT = 64  # 불량 유형 버튼 줄의 높이
BIG_BUTTON_WIDTH = 200  # OK/NG 버튼 (터치로도 누르기 쉬운 크기)
BIG_BUTTON_HEIGHT = 60
SMALL_BUTTON_WIDTH = 170

_MESSAGE_LEVELS = {"info": "muted", "warning": "warn", "error": "error"}


class InspectionView(QWidget):
    """검사 화면."""

    def __init__(
        self,
        service: InspectionService,
        bridge: ServiceBridge,
        defect_types: tuple[tuple[str, str], ...],
        camera_views: Callable[[], dict[int, ports.CameraView]],
        load_image: Callable[[str], np.ndarray | None],
        parent: QWidget | None = None,
    ) -> None:
        """service 는 검사 흐름, bridge 는 알림 연결부, defect_types 는 (코드, 이름) 목록,
        camera_views 는 면별 실시간 정보를 돌려주는 함수, load_image 는 저장된 이미지를 읽는 함수."""
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._service = service
        self._bridge = bridge
        self._defect_types = defect_types
        self._camera_views = camera_views
        self._load_image = load_image

        self._ng_mode = False  # NG 를 고르는 중
        self._amend_mode = False  # 직전 확정을 고치는 중
        self._starting = False  # 촬영 요청을 보냈고 아직 시작 알림이 오지 않음
        self._zoom: int | None = None
        self._flash: tuple[str, str] | None = None
        self._confirmed_count = 0

        self._build_ui()
        self._build_shortcuts()

        bridge.event.connect(self._on_event)
        bridge.failed.connect(self._on_failed)

        self._live_timer = QTimer(self)
        self._live_timer.setInterval(LIVE_INTERVAL_MS)
        self._live_timer.timeout.connect(self._refresh_live)
        self._live_timer.start()

        self._message_timer = QTimer(self)
        self._message_timer.setSingleShot(True)
        self._message_timer.timeout.connect(self._hide_message)

        self._apply_state()

    # ------------------------------------------------------------------ 만들기

    def _build_ui(self) -> None:
        """위에서 아래로: 상단 바, 안내 줄, 영상 격자(가장 크게), 불량 유형 줄(NG 일 때만), 판정 줄."""
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_top_bar())

        self._message = QLabel()
        self._message.setObjectName("message")
        self._message.setWordWrap(True)
        self._message.hide()
        root.addWidget(self._message)

        root.addWidget(self._build_grid(), 1)
        root.addWidget(self._build_defect_row())
        root.addWidget(self._build_action_bar())

    def _build_top_bar(self) -> QFrame:
        """제품 ID 입력, 확정 건수, 현재 상태를 보여주는 상단 바."""
        bar = QFrame()
        bar.setObjectName("topBar")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(12)

        label = QLabel("제품 ID")
        label.setProperty("role", "muted")
        layout.addWidget(label)

        self._product_edit = ProductEdit()
        self._product_edit.setFixedWidth(360)
        self._product_edit.setPlaceholderText("바코드를 스캔하거나 입력")
        self._product_edit.returnPressed.connect(self._submit)
        layout.addWidget(self._product_edit)
        layout.addStretch(1)

        self._count_label = QLabel()
        self._count_label.setProperty("role", "muted")
        layout.addWidget(self._count_label)

        self._state_label = QLabel()
        self._state_label.setMinimumWidth(90)
        self._state_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self._state_label)
        return bar

    def _build_grid(self) -> QWidget:
        """영상 칸 5개와 검사 정보 칸으로 이루어진 격자. 화면에서 가장 큰 부분이다."""
        container = QWidget()
        self._grid = QGridLayout(container)
        self._grid.setContentsMargins(16, 12, 16, 12)
        self._grid.setSpacing(12)
        self._tiles = {face: VideoTile(face) for face in range(1, NUM_FACES + 1)}
        for tile in self._tiles.values():
            tile.zoom_requested.connect(self._toggle_zoom)
        self._info = self._build_info_panel()
        self._relayout()
        return container

    def _build_info_panel(self) -> QFrame:
        """6번째 칸: 지금 검사의 제품 ID, 촬영 시각, AI 판정. (저장 위치와 검사 ID 는 숨겨 두고 값만 갱신한다)"""
        frame = QFrame()
        frame.setObjectName("panel")
        form = QGridLayout(frame)
        form.setContentsMargins(16, 14, 16, 14)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(14)
        heading = QLabel("현재 검사")
        heading.setProperty("role", "heading")
        form.addWidget(heading, 0, 0, 1, 2)
        self._info_values: dict[str, QLabel] = {}
        for row, (key, title) in enumerate((("pid", "제품 ID"), ("time", "촬영 시각"), ("path", "저장 위치"), ("id", "검사 ID")), start=1):
            name = QLabel(title)
            name.setProperty("role", "muted")
            value = QLabel("-")
            value.setProperty("role", "mono")
            value.setProperty("emphasis", True)
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            value.setWordWrap(True)
            form.addWidget(name, row, 0, Qt.AlignmentFlag.AlignTop)
            form.addWidget(value, row, 1)
            self._info_values[key] = value
            if key in ("path", "id"):  # 화면을 단순하게: 값은 갱신하되 보이지 않는다 (찾을 때는 이력 화면을 쓴다)
                name.hide()
                value.hide()
        self._ai_values: dict[str, QLabel] = {}
        for row, (key, title) in enumerate((("result", "AI 판정"), ("score", "AI 점수")), start=5):
            name = QLabel(title)
            name.setProperty("role", "muted")
            value = QLabel("-")
            value.setProperty("role", "mono")
            value.setProperty("emphasis", True)
            form.addWidget(name, row, 0)
            form.addWidget(value, row, 1)
            self._ai_values[key] = value
        self._ai_values["score"].setToolTip("1.00 이상이면 AI 가 이상으로 봅니다. 면 중 가장 높은 값입니다")
        form.setRowStretch(7, 1)
        form.setColumnStretch(1, 1)
        return frame

    def _build_defect_row(self) -> QListWidget:
        """불량 유형을 가로 버튼 줄로 보여준다. NG 를 고르는 중일 때만 나타난다."""
        self._defect_list = QListWidget()
        self._defect_list.setObjectName("defects")
        self._defect_list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._defect_list.setFlow(QListView.Flow.LeftToRight)
        self._defect_list.setWrapping(True)
        self._defect_list.setSpacing(6)
        self._defect_list.setFixedHeight(DEFECT_ROW_HEIGHT)
        self._defect_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._defect_list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        for index, (code, name) in enumerate(self._defect_types, start=1):
            item = QListWidgetItem(f"{index}   {name}")
            item.setData(Qt.ItemDataRole.UserRole, code)
            self._defect_list.addItem(item)
        self._defect_list.itemClicked.connect(self._on_defect_clicked)
        self._defect_list.itemDoubleClicked.connect(lambda _item: self._submit())
        self._defect_list.hide()
        return self._defect_list

    def _build_action_bar(self) -> QFrame:
        """맨 아래 판정 줄: 왼쪽에 지금 상태와 안내, 가운데 OK/NG 큰 버튼, 오른쪽에 작은 보조 버튼."""
        bar = QFrame()
        bar.setObjectName("actionBar")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(12)

        status = QVBoxLayout()
        status.setSpacing(0)
        self._result_label = QLabel()
        self._result_label.setObjectName("result")  # 글자 크기는 스타일시트(theme.py)에서 정한다
        self._result_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        status.addWidget(self._result_label)
        self._hint_label = QLabel()
        self._hint_label.setProperty("role", "muted")
        self._hint_label.setWordWrap(True)
        status.addWidget(self._hint_label)
        layout.addLayout(status, 1)

        self._ok_button = ShortcutButton("OK 확정", "Enter")
        self._ok_button.setProperty("primary", True)
        self._ok_button.clicked.connect(self._on_ok_clicked)
        self._ng_button = ShortcutButton("NG 확정", "N")
        self._ng_button.clicked.connect(self._on_ng_clicked)
        for button in (self._ok_button, self._ng_button):
            button.setProperty("big", True)
            button.setMinimumSize(BIG_BUTTON_WIDTH, BIG_BUTTON_HEIGHT)
            layout.addWidget(button)
        layout.addSpacing(16)

        self._amend_button = ShortcutButton("직전 수정", "Ctrl+Z")
        self._amend_button.clicked.connect(self._start_amend)
        self._recapture_button = ShortcutButton("다시 촬영", "R")
        self._recapture_button.clicked.connect(self._recapture)
        self._cancel_button = ShortcutButton("판정 없이 종료", "Esc")
        self._cancel_button.clicked.connect(self._escape)
        for button in (self._amend_button, self._recapture_button, self._cancel_button):
            button.setMinimumWidth(SMALL_BUTTON_WIDTH)
            button.setProperty("secondary", True)
            layout.addWidget(button)
        return bar

    def _build_shortcuts(self) -> None:
        """키보드 단축키. 입력칸에 글자를 칠 때는 글자 키(Space, N, 숫자)가 입력칸으로 가고, Enter 와 Esc 는 동작한다."""
        def bind(sequence: str, handler: Callable[[], None]) -> None:
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.activated.connect(handler)

        bind("Return", self._submit)
        bind("Enter", self._submit)
        bind("Space", self._start)
        bind("N", self._toggle_ng)
        bind("R", self._recapture)
        bind("Escape", self._escape)
        bind("Ctrl+Z", self._start_amend)
        for number in range(1, NUM_FACES + 1):
            bind(str(number), lambda n=number: self._select_defect(n))
            bind(f"Alt+{number}", lambda n=number: self._toggle_zoom(n))

    # ------------------------------------------------------------------ 배치

    def _relayout(self) -> None:
        """영상 칸을 격자에 배치한다. 확대 중이면 선택한 면 하나가 전체를 차지한다."""
        while self._grid.count():
            self._grid.takeAt(0)
        for tile in self._tiles.values():
            tile.setVisible(False)
        self._info.setVisible(False)
        if self._zoom is not None:
            tile = self._tiles[self._zoom]
            self._grid.addWidget(tile, 0, 0, 2, 3)
            tile.setVisible(True)
        else:
            positions = {1: (0, 0), 2: (0, 1), 3: (0, 2), 4: (1, 0), 5: (1, 1)}
            for face, (row, col) in positions.items():
                self._grid.addWidget(self._tiles[face], row, col)
                self._tiles[face].setVisible(True)
            self._grid.addWidget(self._info, 1, 2)
            self._info.setVisible(True)
        for index in range(3):
            self._grid.setColumnStretch(index, 1)
        for index in range(2):
            self._grid.setRowStretch(index, 1)

    def _toggle_zoom(self, face: int) -> None:
        """면을 확대하거나, 이미 확대 중이면 원래대로 돌린다."""
        self._zoom = None if self._zoom == face else face
        self._relayout()

    # ------------------------------------------------------------------ 상태 반영

    @property
    def _state(self) -> ServiceState:
        """검사 흐름의 현재 상태."""
        return self._service.state

    def _in_review(self) -> bool:
        """OK/NG 를 정하는 중인지 (새 검사의 판정 대기, 또는 직전 수정)."""
        return self._state is ServiceState.AWAITING_REVIEW or self._amend_mode

    def _on_event(self, event: ServiceEvent) -> None:
        """검사 흐름의 알림을 받는다. (메인 스레드에서 불린다)"""
        self._starting = False
        if event.message:
            self._show_message(event.message, _MESSAGE_LEVELS.get(event.level, "muted"))
        if event.state is ServiceState.IDLE and event.inspection is not None and event.inspection.is_confirmed:
            if event.message and event.message.endswith("확정"):  # '로 수정' 은 새 확정이 아니므로 세지 않는다
                self._confirmed_count += 1
            result = event.inspection.human_result
            self._flash = (result.value, "ok" if result is Result.OK else "error")
            QTimer.singleShot(FLASH_MS, self._clear_flash)
            self._ng_mode = False
            self._amend_mode = False
        if event.state is ServiceState.IDLE:
            self._clear_defect_selection()
            for tile in self._tiles.values():
                tile.clear()
        if event.state is ServiceState.AWAITING_REVIEW and event.inspection is not None:
            self._show_saved_images(event.inspection)
        self._apply_state(event.inspection)

    def _on_failed(self, message: str) -> None:
        """백그라운드 동작이 실패했을 때."""
        self._starting = False
        self._show_message(message, "error")
        self._apply_state()

    def _apply_state(self, inspection: Inspection | None = None) -> None:
        """현재 상태에 맞게 입력칸, 버튼, 결과 표시를 갱신한다."""
        state = self._state
        review = self._in_review()
        idle = state is ServiceState.IDLE and not self._amend_mode

        self._product_edit.setEnabled(idle and not self._starting)
        self._ok_button.setEnabled(review)
        self._ng_button.setEnabled(review)
        self._defect_list.setEnabled(review)
        self._defect_list.setVisible(self._ng_mode and review)
        self._amend_button.setEnabled(idle and not self._starting and self._service.last_confirmed is not None)
        self._recapture_button.setEnabled(state is ServiceState.AWAITING_REVIEW)
        self._cancel_button.setEnabled(review)
        self._cancel_button.set_name("수정 취소" if self._amend_mode else "판정 없이 종료")
        self._ng_button.set_active(self._ng_mode and review)
        self._defect_list.setProperty("ngMode", self._ng_mode and review)
        self._defect_list.style().unpolish(self._defect_list)
        self._defect_list.style().polish(self._defect_list)

        if inspection is not None:
            self._update_info(inspection)
        elif state is ServiceState.IDLE and not self._amend_mode:
            self._update_info(None)

        self._state_label.setText({ServiceState.IDLE: "대기 중", ServiceState.CAPTURING: "촬영 중", ServiceState.AWAITING_REVIEW: "판정 대기"}[state])
        set_level(self._state_label, "accent" if state is ServiceState.CAPTURING else "muted")
        self._count_label.setText(f"확정 {self._confirmed_count}건")
        self._refresh_result()
        if idle and not self._starting:
            if not self._product_edit.hasFocus():
                self._product_edit.setFocus()
        elif review:
            self.setFocus()  # 입력칸이 꺼지면 포커스를 이 화면으로 옮겨, 글자 단축키(N, 숫자)가 동작하게 한다

    def _refresh_result(self) -> None:
        """큰 판정 글자와 그 아래 안내 문구를 현재 상태에 맞게 바꾼다."""
        state = self._state
        if self._flash is not None:
            text, level = self._flash
            hint = ""
        elif state is ServiceState.CAPTURING or self._starting:
            text, level, hint = "촬영 중", "accent", "잠시 기다리세요"
        elif self._in_review():
            if self._ng_mode:
                selected = self._selected_defect()
                text, level = "NG", "error"
                hint = selected[1] if selected else "불량 유형을 선택하세요 (1~5)"
            else:
                text, level = ("수정" if self._amend_mode else "판정 대기"), "warn"
                hint = "직전 검사를 고칩니다. OK 는 Enter, 불량이면 N" if self._amend_mode else "OK 는 Enter, 불량이면 N"
        else:
            text, level = "대기", "muted"
            hint = "제품 ID 입력 후 Enter 또는 Space"
        self._result_label.setText(text)
        set_level(self._result_label, level)
        self._hint_label.setText(hint)

    def _clear_flash(self) -> None:
        """확정 결과 강조를 끝낸다."""
        self._flash = None
        self._refresh_result()

    def _update_info(self, inspection: Inspection | None) -> None:
        """검사 정보 칸을 채우거나 비운다."""
        values = self._info_values
        self._update_ai(inspection)
        if inspection is None:
            for label in values.values():
                label.setText("-")
            return
        values["pid"].setText(inspection.product_id)
        values["time"].setText(self._format_time(inspection.started_at))
        values["path"].setText(inspection.faces[0].rel_path.rsplit("/", 1)[0] if inspection.faces else "-")
        values["id"].setText(str(inspection.inspection_id)[:8])

    def _update_ai(self, inspection: Inspection | None) -> None:
        """AI 판정과 점수를 보여준다. 판정이 없으면(AI 미사용, 실패) '-'. NG 만 색을 붙인다."""
        result, score = self._ai_values["result"], self._ai_values["score"]
        if inspection is None or inspection.ai_result is None:
            result.setText("-")
            score.setText("-")
            set_level(result, "")
            return
        result.setText(inspection.ai_result.value)
        set_level(result, "error" if inspection.ai_result is Result.NG else "")
        score.setText(f"{inspection.ai_score:.2f}" if inspection.ai_score is not None else "-")

    def show_notice(self, text: str, level: str = "warning") -> None:
        """시작할 때 알려야 할 문구(예: AI 모델 오류)를 안내 줄에 보여준다. level: info, warning, error."""
        self._show_message(text, _MESSAGE_LEVELS.get(level, "muted"))

    @staticmethod
    def _format_time(value: datetime) -> str:
        """시각을 '월-일 시:분:초' 로 보여준다."""
        return value.astimezone().strftime("%m-%d %H:%M:%S")

    def _show_saved_images(self, inspection: Inspection) -> None:
        """촬영해서 디스크에 저장한 이미지를 영상 칸에 보여준다. (실제로 저장된 파일을 읽으므로 작업자가 저장 결과를 확인하게 된다)"""
        saved = {face.face: face for face in inspection.faces}
        for face, tile in self._tiles.items():
            if face in saved:
                tile.set_image(self._load_image(saved[face].rel_path), "저장됨")
            else:
                tile.clear()

    def _refresh_live(self) -> None:
        """대기 중이면 실시간 영상으로, 그 밖에는 연결 상태만 갱신한다."""
        try:
            views = self._camera_views()
        except Exception:
            logger.exception("카메라 화면 정보를 가져오지 못했습니다")
            return
        live = self._state is ServiceState.IDLE and not self._amend_mode
        for face, tile in self._tiles.items():
            view = views.get(face)
            if view is None:
                tile.set_state(ports.STOPPED)
            elif live:
                tile.set_view(view.state, view.image)
            else:
                tile.set_state(view.state)

    # ------------------------------------------------------------------ 안내 문구

    def _show_message(self, text: str, level: str) -> None:
        """상단 바 아래에 안내 문구를 보여준다. 오류가 아니면 잠시 뒤 지운다."""
        self._message.setText(text)
        set_level(self._message, level)
        self._message.show()
        if level == "error":
            self._message_timer.stop()
        else:
            self._message_timer.start(MESSAGE_MS)

    def _hide_message(self) -> None:
        """안내 문구를 숨긴다."""
        self._message.hide()

    # ------------------------------------------------------------------ 입력 처리

    def _selected_defect(self) -> tuple[str, str] | None:
        """선택된 불량 유형 (코드, 이름). 없으면 None."""
        item = self._defect_list.currentItem()
        if item is None or not item.isSelected():
            return None
        index = self._defect_list.row(item)
        return self._defect_types[index]

    def _clear_defect_selection(self) -> None:
        """불량 유형 선택과 NG 선택 상태를 지운다."""
        self._defect_list.clearSelection()
        self._defect_list.setCurrentItem(None)
        self._ng_mode = False

    def _select_defect(self, number: int) -> None:
        """번호(1부터)로 불량 유형을 고른다. NG 를 고르는 중일 때만 동작한다."""
        if not self._in_review() or not self._ng_mode or not 1 <= number <= len(self._defect_types):
            return
        self._defect_list.setCurrentRow(number - 1)
        self._defect_list.item(number - 1).setSelected(True)
        self._apply_state()

    def _on_defect_clicked(self, _item: QListWidgetItem) -> None:
        """불량 유형을 클릭하면 NG 를 고르는 것으로 본다."""
        if self._in_review():
            self._ng_mode = True
            self._apply_state()

    def _toggle_ng(self) -> None:
        """N 키: NG 선택 상태를 켜고 끈다."""
        if not self._in_review():
            return
        self._ng_mode = not self._ng_mode
        if not self._ng_mode:
            self._clear_defect_selection()
        self._apply_state()

    def _on_ok_clicked(self) -> None:
        """OK 확정 버튼."""
        self._ng_mode = False
        self._clear_defect_selection()
        self._submit()

    def _on_ng_clicked(self) -> None:
        """NG 확정 버튼: 처음 누르면 NG 선택 상태로, 유형을 고른 뒤 누르면 확정."""
        if not self._ng_mode:
            self._ng_mode = True
            self._apply_state()
            if self._selected_defect() is None:
                self._show_message("불량 유형을 선택한 뒤 NG 확정을 누르세요", "warn")
            return
        self._submit()

    def _submit(self) -> None:
        """Enter: 상태에 따라 촬영을 시작하거나 판정을 확정한다."""
        if self._in_review():
            self._confirm_current()
        elif self._state is ServiceState.IDLE:
            self._start()

    def _start(self) -> None:
        """제품 ID 로 촬영을 시작한다. (별도 스레드에서 실행해 화면이 멈추지 않는다)"""
        if self._state is not ServiceState.IDLE or self._amend_mode or self._starting:
            return
        product_id = self._product_edit.text().strip()
        if not product_id:
            self._show_message("제품 ID 를 입력하세요", "warn")
            self._product_edit.setFocus()
            return
        self._starting = True
        self._message.hide()
        self._apply_state()
        self._bridge.run_async(lambda: self._service.start_inspection(product_id))

    def _confirm_current(self) -> None:
        """OK 또는 NG 를 확정한다. NG 는 불량 유형이 필요하다."""
        if self._ng_mode:
            selected = self._selected_defect()
            if selected is None:
                self._show_message("불량 유형을 선택하세요 (1~5)", "warn")
                return
            result, defect = Result.NG, selected[0]
        else:
            result, defect = Result.OK, None
        try:
            if self._amend_mode:
                self._service.amend_last(result, defect)
            else:
                self._service.confirm(result, defect)
        except (InspectionError, ValueError) as exc:
            self._show_message(str(exc), "error")
            self._apply_state()

    def _start_amend(self) -> None:
        """Ctrl+Z: 직전에 확정한 검사의 판정을 고치는 상태로 들어간다."""
        if self._state is not ServiceState.IDLE or self._amend_mode or self._starting or self._service.last_confirmed is None:
            return
        last = self._service.last_confirmed
        self._amend_mode = True
        self._ng_mode = False
        self._update_info(last)
        self._show_message(f"직전 검사({last.product_id}, {last.human_result.value})를 수정합니다", "muted")
        self._apply_state(last)

    def _recapture(self) -> None:
        """R 키: 같은 제품을 다시 촬영한다. 이전 촬영은 '미확정'으로 남는다."""
        if self._state is not ServiceState.AWAITING_REVIEW or self._starting:
            return
        self._starting = True
        self._ng_mode = False
        self._clear_defect_selection()
        self._apply_state()
        self._bridge.run_async(self._service.recapture)

    def _escape(self) -> None:
        """Esc: NG 선택 중이면 선택을 풀고, 수정 중이면 수정을 취소하고, 판정 대기 중이면 판정 없이 종료한다."""
        if self._ng_mode and self._in_review():
            self._ng_mode = False
            self._clear_defect_selection()
            self._apply_state()
        elif self._amend_mode:
            self._amend_mode = False
            self._update_info(None)
            self._apply_state()
        elif self._state is ServiceState.AWAITING_REVIEW:
            try:
                self._service.cancel()
            except InspectionError as exc:
                self._show_message(str(exc), "error")

    # ------------------------------------------------------------------ 마무리

    def focus_input(self) -> None:
        """다른 탭에서 돌아왔을 때 입력할 수 있는 곳으로 포커스를 돌린다."""
        if self._product_edit.isEnabled():
            self._product_edit.setFocus()
        else:
            self.setFocus()

    def shutdown(self) -> None:
        """타이머를 멈춘다. 창을 닫을 때 부른다."""
        self._live_timer.stop()
        self._message_timer.stop()
