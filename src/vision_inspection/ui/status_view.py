"""화면 C: 상태. 카메라, DB, 저장소, USB 상태와 최근 오류를 읽기 전용으로 보여준다. (설계: docs/design/ui-wireframe.md 4장)

설정 파일은 화면에서 고치지 않는다. 정보는 조립하는 쪽(app.py)이 넣어 준 함수로 받는다.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from PySide6.QtCore import QDate, Qt, QTimer
from PySide6.QtWidgets import (
    QDateEdit,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from vision_inspection.core.inspection_service import DISK_BLOCK_GB
from vision_inspection.domain.usb import UsbResult
from vision_inspection.ui import ports
from vision_inspection.ui.bridge import JobBridge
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
        outer = self._outer = QVBoxLayout(self)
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

    def add_layout(self, layout: QHBoxLayout) -> None:
        """줄 아래, 남는 공간 앞에 배치를 추가한다."""
        self._outer.insertLayout(self._outer.count() - 1, layout)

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

    def __init__(
        self,
        provider: Callable[[], ports.DetailedStatus],
        outbox_warn_count: int,
        disk_warn_gb: float,
        usb: ports.UsbPort | None = None,
        parent: QWidget | None = None,
    ) -> None:
        """provider 는 현재 상태를 돌려주는 함수. outbox_warn_count 이상이면 대기 건수를 빨강, disk_warn_gb 미만이면 디스크를 노랑으로 보인다.
        usb 는 백업과 내보내기를 실행하는 담당이다. 없으면 USB 버튼을 보이지 않는다."""
        super().__init__(parent)
        self._usb_port = usb
        self._running = False
        self._progress = ""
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
        for key, title in (("root", "이미지 위치"), ("disk", "디스크 여유"), ("ai", "AI 모델")):
            self._storage.add_row(key, title)
        self._usb = _Section("USB")
        self._usb.add_row("state", "상태")
        self._usb.add_row("result", "마지막 결과")
        self._usb.add_row("progress", "진행")
        self._build_usb_controls()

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

        self._summary = QLabel()
        self._summary.setObjectName("summary")

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(self._summary)
        root.addLayout(grid, 3)
        root.addLayout(log_box, 2)

    def _build_usb_controls(self) -> None:
        """USB 구역의 버튼: 백업 실행, 기간 내보내기, 중지."""
        self._jobs = JobBridge(self)
        self._jobs.done.connect(self._on_job_done)
        self._jobs.failed.connect(self._on_job_failed)
        self._tick = QTimer(self)
        self._tick.setInterval(300)
        self._tick.timeout.connect(self._show_progress)

        today = QDate.currentDate()
        self._from = QDateEdit(today)
        self._to = QDateEdit(today)
        for edit in (self._from, self._to):
            edit.setDisplayFormat("yyyy-MM-dd")
            edit.setCalendarPopup(True)
        self._backup_button = QPushButton("백업 실행")
        self._backup_button.clicked.connect(self._start_backup)
        self._export_button = QPushButton("내보내기")
        self._export_button.clicked.connect(self._start_export)
        self._stop_button = QPushButton("중지")
        self._stop_button.clicked.connect(self._stop_job)

        top = QHBoxLayout()
        top.addWidget(self._backup_button)
        top.addWidget(self._stop_button)
        top.addStretch(1)
        bottom = QHBoxLayout()
        range_label = QLabel("기간")
        range_label.setProperty("role", "muted")
        tilde = QLabel("~")
        for widget in (range_label, self._from, tilde, self._to, self._export_button):
            bottom.addWidget(widget)
        bottom.addStretch(1)
        self._usb.add_layout(top)
        self._usb.add_layout(bottom)
        for button in (self._backup_button, self._export_button, self._stop_button):
            button.setMinimumWidth(96)
        if self._usb_port is None:
            for widget in (self._backup_button, self._export_button, self._stop_button, self._from, self._to, range_label, tilde):
                widget.hide()
        self._update_usb_buttons("-")

    def _update_usb_buttons(self, usb_text: str) -> None:
        """USB 가 연결되어 있고 작업 중이 아닐 때만 시작 버튼을 켠다."""
        ready = self._usb_port is not None and usb_text.endswith("연결됨") and not self._running
        self._backup_button.setEnabled(ready)
        self._export_button.setEnabled(ready)
        self._stop_button.setEnabled(self._running)

    def _set_progress(self, text: str) -> None:
        """진행 글자를 기록한다. (작업 스레드에서 불린다. 화면은 타이머가 읽어서 갱신한다)"""
        self._progress = text

    def _show_progress(self) -> None:
        """진행 글자를 화면에 반영한다."""
        self._usb.set_value("progress", self._progress or "-", "" if self._progress else "muted")

    def _begin(self, label: str, func: Callable[[], object]) -> None:
        """USB 작업을 시작한다. 이미 실행 중이면 무시한다."""
        if self._running or self._usb_port is None:
            return
        self._running = True
        self._progress = f"{label} 시작"
        self._usb.set_value("result", "-", "muted")
        self._update_usb_buttons("")
        self._show_progress()
        self._tick.start()
        self._jobs.run(func)

    def _start_backup(self) -> None:
        """백업 버튼."""
        port = self._usb_port
        self._begin("백업", lambda: port.backup(self._set_progress))

    def _start_export(self) -> None:
        """내보내기 버튼."""
        port = self._usb_port
        start, end = self._from.date().toPython(), self._to.date().toPython()
        self._begin("내보내기", lambda: port.export(start, end, self._set_progress))

    def _stop_job(self) -> None:
        """중지 버튼. 지금 복사 중인 파일까지만 끝내고 멈춘다."""
        if self._usb_port is not None and self._running:
            self._usb_port.cancel()
            self._set_progress("중지하는 중")

    def _finish(self) -> None:
        """작업이 끝났을 때 공통 정리."""
        self._running = False
        self._tick.stop()
        self._progress = ""
        self._show_progress()
        if self._usb_port is not None:
            self._update_usb_buttons(self._usb_port.status_text())

    def _on_job_done(self, result: UsbResult) -> None:
        """작업이 끝났다. 요약과 경고 몇 줄을 보여준다. (전체 내용은 로그에 있다)"""
        text = result.summary()
        if result.warnings:
            text += "\n" + "\n".join(result.warnings[:3])
            if len(result.warnings) > 3:
                text += f"\n(외 {len(result.warnings) - 3}건은 로그 참고)"
        level = "error" if result.failed or result.cancelled else ("warn" if result.warnings else "")
        self._usb.set_value("result", text, level)
        self._finish()

    def _on_job_failed(self, message: str) -> None:
        """작업을 시작하지 못했거나 중간에 멈췄다."""
        self._usb.set_value("result", message, "error")
        self._finish()

    @property
    def usb_running(self) -> bool:
        """USB 작업이 실행 중인지. (테스트용)"""
        return self._running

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
        self._show_summary(info)
        self._show_cameras(info)
        self._show_db(info)
        self._show_storage(info)
        self._usb.set_value("state", info.usb_text, "muted" if info.usb_text == "-" else ("warn" if info.usb_text.endswith("없음") else ""))
        self._update_usb_buttons(info.usb_text)
        text = "\n".join(info.recent_problems) if info.recent_problems else "없음"
        if text != self._log.toPlainText():
            self._log.setPlainText(text)
            self._log.verticalScrollBar().setValue(self._log.verticalScrollBar().maximum())

    @property
    def summary_text(self) -> str:
        """맨 위 한 줄 요약. (테스트용)"""
        return self._summary.text()

    def _show_summary(self, info: ports.DetailedStatus) -> None:
        """맨 위에 '모두 정상' 또는 '확인 필요: ...' 를 한 줄로 보여준다. 자세한 내용은 아래 구역에서 본다."""
        problems: list[str] = []
        severe = False
        down = [str(c.face) for c in info.cameras if c.state != ports.CONNECTED]
        if down:
            problems.append("카메라 " + ", ".join(down))
        if info.db_connected is False:
            problems.append("DB 끊김")
        if info.pending >= self._outbox_warn:
            problems.append(f"전송 대기 {info.pending}건")
            severe = True
        if info.failed:
            problems.append(f"전송 불가 {info.failed}건")
            severe = True
        if info.disk_free_gb is not None and info.disk_free_gb < self._disk_warn:
            problems.append(f"디스크 {info.disk_free_gb:,.0f} GB 남음")
            severe = severe or info.disk_free_gb < DISK_BLOCK_GB
        if info.ai_text.startswith("오류"):
            problems.append("AI 모델 오류")
            severe = True
        if problems:
            self._summary.setText("확인 필요: " + " / ".join(problems))
            set_level(self._summary, "error" if severe else "warn")
        else:
            self._summary.setText("모두 정상")
            set_level(self._summary, "ok")

    def _show_cameras(self, info: ports.DetailedStatus) -> None:
        """카메라 5대의 연결 상태와 마지막 프레임 시각."""
        for cam in info.cameras:
            text, level = _STATE_TEXT.get(cam.state, ("-", "muted"))
            extra = f"   재연결 {cam.reconnects}회" if cam.reconnects is not None else ""
            self._cameras.set_value(f"cam{cam.face}", f"{text}   마지막 화면 {_age_text(cam.last_frame_age_s)}{extra}", level)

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
        ai_level = "error" if info.ai_text.startswith("오류") else ("muted" if info.ai_text == "사용 안 함" else "")
        self._storage.set_value("ai", info.ai_text, ai_level)
        if info.disk_free_gb is None:
            self._storage.set_value("disk", "-", "muted")
            return
        level = "error" if info.disk_free_gb < DISK_BLOCK_GB else ("warn" if info.disk_free_gb < self._disk_warn else "")
        self._storage.set_value("disk", f"{info.disk_label} {info.disk_free_gb:,.0f} GB 남음", level)

