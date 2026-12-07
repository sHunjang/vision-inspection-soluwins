"""메인 창: 검사 화면과 하단 상태 표시줄. (설계: docs/design/ui-wireframe.md 2장)"""

from __future__ import annotations

import logging
from collections.abc import Callable

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QCloseEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from vision_inspection import __version__
from vision_inspection.core.inspection_service import DISK_BLOCK_GB
from vision_inspection.ui import ports
from vision_inspection.ui.history_view import HistoryView
from vision_inspection.ui.inspection_view import InspectionView
from vision_inspection.ui.status_view import StatusView
from vision_inspection.ui.theme import set_level
from vision_inspection.ui.widgets import CameraDots

logger = logging.getLogger(__name__)

STATUS_INTERVAL_MS = 1000
WINDOW_TITLE = "PCB 외관 검사"
PAGES = (("검사", "F1"), ("이력", "F2"), ("상태", "F3"))  # (탭 이름, 단축키)


class StatusBar(QFrame):
    """하단 상태 표시줄: 카메라 5대, DB, 대기 건수, 디스크, USB. 정상일 때는 무채색, 이상일 때만 색이 붙는다."""

    def __init__(self, outbox_warn_count: int, disk_warn_gb: float, parent: QWidget | None = None) -> None:
        """outbox_warn_count 이상 쌓이면 빨강, disk_warn_gb 미만이면 노랑으로 표시한다."""
        super().__init__(parent)
        self.setObjectName("statusBar")
        self._outbox_warn = outbox_warn_count
        self._disk_warn = disk_warn_gb

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 6, 16, 6)
        layout.setSpacing(24)

        self._dots = CameraDots()
        layout.addWidget(self._dots)
        self._db = self._metric(layout, "DB")
        self._queue = self._metric(layout, "대기")
        self._disk = self._metric(layout, "디스크")
        self._usb = self._metric(layout, "USB")
        layout.addStretch(1)
        hint = QLabel("촬영 Space   확정 Enter   NG N   종료 Esc")
        hint.setProperty("role", "muted")
        layout.addWidget(hint)

    @staticmethod
    def _metric(layout: QHBoxLayout, title: str) -> QLabel:
        """'이름 값' 한 쌍을 만들고 값 라벨을 돌려준다."""
        box = QHBoxLayout()
        box.setSpacing(8)
        name = QLabel(title)
        name.setProperty("role", "muted")
        value = QLabel("-")
        value.setProperty("role", "mono")
        box.addWidget(name)
        box.addWidget(value)
        layout.addLayout(box)
        return value

    @property
    def values(self) -> dict[str, str]:
        """표시 중인 글자. (테스트용)"""
        return {"db": self._db.text(), "queue": self._queue.text(), "disk": self._disk.text(), "usb": self._usb.text()}

    def update_status(self, camera_states: dict[int, str], info: ports.StatusInfo) -> None:
        """카메라 상태와 시스템 상태를 갱신한다."""
        self._dots.set_states(camera_states)

        if info.db_connected is None:
            self._db.setText("확인 전")
            set_level(self._db, "muted")
        elif info.db_connected:
            self._db.setText("연결됨")
            set_level(self._db, "")
        else:
            self._db.setText("끊김")
            set_level(self._db, "warn")

        text = f"{info.pending}건"
        level = ""
        if info.pending >= self._outbox_warn:
            level = "error"
        elif info.pending > 0:
            level = "warn"
        if info.failed > 0:
            text += f"  보관 {info.failed}건"
            level = "error"
        self._queue.setText(text)
        set_level(self._queue, level)

        if info.disk_free_gb is None:
            self._disk.setText("-")
            set_level(self._disk, "muted")
        else:
            self._disk.setText(f"{info.disk_label} {info.disk_free_gb:,.0f} GB")
            if info.disk_free_gb < DISK_BLOCK_GB:
                set_level(self._disk, "error")
            elif info.disk_free_gb < self._disk_warn:
                set_level(self._disk, "warn")
            else:
                set_level(self._disk, "")

        self._usb.setText(info.usb_text)
        set_level(self._usb, "muted" if info.usb_text == "-" else "")


class MainWindow(QMainWindow):
    """검사 화면과 상태 표시줄을 담는 창."""

    def __init__(
        self,
        view: InspectionView,
        history_view: HistoryView,
        status_view: StatusView,
        status_provider: Callable[[], ports.StatusInfo],
        camera_views: Callable[[], dict[int, ports.CameraView]],
        outbox_warn_count: int,
        disk_warn_gb: float,
        on_close: Callable[[], None] | None = None,
        banner: str | None = None,
    ) -> None:
        """view 는 검사 화면, history_view 는 이력 화면, status_view 는 상태 화면, status_provider 는 상태 정보를 돌려주는 함수, camera_views 는 카메라 상태 확인용.
        banner 가 있으면 화면 맨 위에 눈에 띄는 경고 줄과 창 제목에 그 문구를 보여준다. (예: 샘플 영상 사용 중)"""
        super().__init__()
        self.setWindowTitle(f"{WINDOW_TITLE}  v{__version__}" + (f"  [{banner}]" if banner else ""))
        self.setMinimumSize(1280, 720)
        self.resize(1600, 900)
        self._view = view
        self._history_view = history_view
        self._status_view = status_view
        self._status_provider = status_provider
        self._camera_views = camera_views
        self._on_close = on_close

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.banner = QLabel(banner or "")
        self.banner.setObjectName("banner")
        self.banner.setVisible(bool(banner))
        layout.addWidget(self.banner)
        layout.addWidget(self._build_nav())
        self._pages = QStackedWidget()
        for page in (view, history_view, status_view):
            self._pages.addWidget(page)
        layout.addWidget(self._pages, 1)
        self.status_bar = StatusBar(outbox_warn_count, disk_warn_gb)
        layout.addWidget(self.status_bar)
        self.setCentralWidget(central)

        self._timer = QTimer(self)
        self._timer.setInterval(STATUS_INTERVAL_MS)
        self._timer.timeout.connect(self.refresh_status)
        self._timer.start()
        self.refresh_status()

    def _build_nav(self) -> QFrame:
        """맨 위 탭 줄: 검사 | 이력 | 상태. 단축키는 F1~F3."""
        nav = QFrame()
        nav.setObjectName("navBar")
        row = QHBoxLayout(nav)
        row.setContentsMargins(16, 0, 16, 0)
        row.setSpacing(4)
        title = QLabel(WINDOW_TITLE)
        title.setProperty("role", "muted")
        row.addWidget(title)
        row.addSpacing(24)
        group = QButtonGroup(self)
        self._tabs: list[QPushButton] = []
        for index, (name, key) in enumerate(PAGES):
            button = QPushButton(f"{name}  {key}")
            button.setObjectName("tab")
            button.setCheckable(True)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.clicked.connect(lambda _checked=False, i=index: self.show_page(i))
            group.addButton(button)
            row.addWidget(button)
            self._tabs.append(button)
            QShortcut(QKeySequence(key), self).activated.connect(lambda i=index: self.show_page(i))
        row.addStretch(1)
        self._tabs[0].setChecked(True)
        return nav

    def show_page(self, index: int) -> None:
        """탭을 바꾼다. 이력과 상태 화면은 열 때마다 최신 정보로 갱신한다."""
        self._tabs[index].setChecked(True)
        self._pages.setCurrentIndex(index)
        if index == 1:
            self._history_view.refresh()
        elif index == 2:
            self._status_view.refresh()
        else:
            self._view.focus_input()

    @property
    def page_index(self) -> int:
        """현재 탭 번호. (테스트용)"""
        return self._pages.currentIndex()

    def refresh_status(self) -> None:
        """상태 표시줄을 갱신한다. 정보를 가져오지 못해도 화면은 멈추지 않는다."""
        try:
            states = {face: v.state for face, v in self._camera_views().items()}
            self.status_bar.update_status(states, self._status_provider())
            if self._pages.currentIndex() == 2:
                self._status_view.refresh()
        except Exception:
            logger.exception("상태 표시줄 갱신 중 오류")

    def closeEvent(self, event: QCloseEvent) -> None:
        """창을 닫을 때 타이머를 멈추고 정리 함수를 부른다."""
        self._timer.stop()
        self._view.shutdown()
        if self._on_close is not None:
            self._on_close()
        super().closeEvent(event)
