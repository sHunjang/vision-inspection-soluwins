"""화면 C: 상태. 카메라, DB, 저장소, USB 상태와 최근 오류를 읽기 전용으로 보여준다. (설계: docs/design/ui-wireframe.md 4장)

설정 파일은 화면에서 고치지 않는다. 정보는 조립하는 쪽(app.py)이 넣어 준 함수로 받는다.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QLabel,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from vision_inspection.core.inspection_service import DISK_BLOCK_GB
from vision_inspection.ui import ports
from vision_inspection.ui.theme import set_level

logger = logging.getLogger(__name__)

_STATE_TEXT = {
    ports.CONNECTED: ("연결됨", ""),
    ports.CONNECTING: ("연결 중", "warn"),
    ports.DISCONNECTED: ("연결 끊김", "warn"),
    ports.STOPPED: ("중지", "muted"),
}


def _age_text(seconds: float | None) -> str:
    """'몇 초 전' 글자. 한 번도 못 받았으면 '-'."""
    if seconds is None:
        return "-"
    return f"{seconds:.1f}초 전" if seconds < 60 else f"{seconds / 60:.0f}분 전"


class _Section(QFrame):
    """제목과 '이름 - 값' 줄들로 이루어진 구역."""

    def __init__(self, title: str) -> None:
        """구역 제목을 받는다."""
        super().__init__()
        self.setObjectName("panel")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 14, 16, 14)
        outer.setSpacing(10)
        heading = QLabel(title)
        heading.setProperty("role", "heading")
        outer.addWidget(heading)
        self._grid = QGridLayout()
        self._grid.setHorizontalSpacing(24)
        self._grid.setVerticalSpacing(8)
        self._grid.setColumnStretch(1, 1)
        outer.addLayout(self._grid)
        outer.addStretch(1)
        self._values: dict[str, QLabel] = {}

    def add_row(self, key: str, title: str) -> None:
        """이름과 값 한 줄을 추가한다."""
        row = self._grid.rowCount()
        name = QLabel(title)
        name.setProperty("role", "muted")
        value = QLabel("-")
        value.setProperty("role", "mono")
        value.setWordWrap(True)
        value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._grid.addWidget(name, row, 0, Qt.AlignmentFlag.AlignTop)
        self._grid.addWidget(value, row, 1)
        self._values[key] = value

    def set_value(self, key: str, text: str, level: str = "") -> None:
        """값 글자와 상태 색을 바꾼다."""
        label = self._values[key]
        label.setText(text)
        set_level(label, level)

    def text(self, key: str) -> str:
        """표시 중인 글자. (테스트용)"""
        return self._values[key].text()


class StatusView(QWidget):
    """상태 화면."""

    def __init__(self, provider: Callable[[], ports.DetailedStatus], outbox_warn_count: int, disk_warn_gb: float, parent: QWidget | None = None) -> None:
        """provider 는 현재 상태를 돌려주는 함수. outbox_warn_count 이상이면 대기 건수를 빨강, disk_warn_gb 미만이면 디스크를 노랑으로 보인다."""
        super().__init__(parent)
        self._provider = provider
        self._outbox_warn = outbox_warn_count
        self._disk_warn = disk_warn_gb

        self._cameras = _Section("카메라")
        for face in range(1, 6):
            self._cameras.add_row(f"cam{face}", f"면 {face}")
        self._db = _Section("DB")
        for key, title in (("conn", "연결"), ("pending", "대기열"), ("failed", "보관(전송 불가)"), ("success", "마지막 전송 성공"), ("error", "마지막 오류")):
            self._db.add_row(key, title)
        self._storage = _Section("저장소")
        for key, title in (("root", "이미지 위치"), ("disk", "디스크 여유")):
            self._storage.add_row(key, title)
        self._usb = _Section("USB")
        self._usb.add_row("state", "상태")

        self._log = QPlainTextEdit()
        self._log.setReadOnly(True)
        self._log.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._log.setMaximumBlockCount(100)
        self._log.setProperty("role", "mono")

        grid = QGridLayout()
        grid.setContentsMargins(16, 16, 16, 16)
        grid.setSpacing(16)
        grid.addWidget(self._cameras, 0, 0)
        grid.addWidget(self._db, 0, 1)
        grid.addWidget(self._storage, 1, 0)
        grid.addWidget(self._usb, 1, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)

        log_title = QLabel("최근 경고, 오류")
        log_title.setProperty("role", "heading")
        log_box = QVBoxLayout()
        log_box.setContentsMargins(16, 0, 16, 16)
        log_box.addWidget(log_title)
        log_box.addWidget(self._log, 1)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addLayout(grid, 3)
        root.addLayout(log_box, 2)

    @property
    def sections(self) -> dict[str, _Section]:
        """구역별 표시 내용. (테스트용)"""
        return {"cameras": self._cameras, "db": self._db, "storage": self._storage, "usb": self._usb}

    @property
    def log_text(self) -> str:
        """표시 중인 로그 글자. (테스트용)"""
        return self._log.toPlainText()

    def refresh(self) -> None:
        """상태를 다시 읽어 표시한다. 읽지 못해도 화면은 멈추지 않는다."""
        try:
            info = self._provider()
        except Exception:
            logger.exception("상태 화면 갱신 중 오류")
            return
        self._show_cameras(info)
        self._show_db(info)
        self._show_storage(info)
        self._usb.set_value("state", info.usb_text, "muted" if info.usb_text == "-" else "")
        text = "\n".join(info.recent_problems) if info.recent_problems else "없음"
        if text != self._log.toPlainText():
            self._log.setPlainText(text)
            self._log.verticalScrollBar().setValue(self._log.verticalScrollBar().maximum())

    def _show_cameras(self, info: ports.DetailedStatus) -> None:
        """카메라 5대의 연결 상태와 마지막 프레임 시각."""
        for cam in info.cameras:
            text, level = _STATE_TEXT.get(cam.state, ("-", "muted"))
            self._cameras.set_value(f"cam{cam.face}", f"{text}   마지막 화면 {_age_text(cam.last_frame_age_s)}", level)

    def _show_db(self, info: ports.DetailedStatus) -> None:
        """DB 연결과 재전송 대기열."""
        if info.db_connected is None:
            self._db.set_value("conn", "확인 전", "muted")
        elif info.db_connected:
            self._db.set_value("conn", "연결됨")
        else:
            self._db.set_value("conn", "끊김. 검사는 계속하고 기록은 대기열에 쌓입니다", "warn")
        level = "error" if info.pending >= self._outbox_warn else ("warn" if info.pending > 0 else "")
        self._db.set_value("pending", f"{info.pending}건", level)
        self._db.set_value("failed", f"{info.failed}건", "error" if info.failed else "")
        success = info.db_last_success_at.astimezone().strftime("%m-%d %H:%M:%S") if info.db_last_success_at else "-"
        self._db.set_value("success", success, "" if info.db_last_success_at else "muted")
        self._db.set_value("error", info.db_last_error or "-", "warn" if info.db_last_error else "muted")

    def _show_storage(self, info: ports.DetailedStatus) -> None:
        """이미지 저장 위치와 디스크 여유."""
        self._storage.set_value("root", info.image_root)
        if info.disk_free_gb is None:
            self._storage.set_value("disk", "-", "muted")
            return
        level = "error" if info.disk_free_gb < DISK_BLOCK_GB else ("warn" if info.disk_free_gb < self._disk_warn else "")
        self._storage.set_value("disk", f"{info.disk_label} {info.disk_free_gb:,.0f} GB 남음", level)

