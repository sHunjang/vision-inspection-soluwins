"""화면이 바깥(카메라, DB, 디스크)에서 받는 정보의 모양.

화면은 camera, storage 모듈을 직접 import 하지 않는다. 대신 조립하는 쪽(app.py)이 이 모양에 맞춘 함수를 만들어 넣어 준다.
설계 근거: docs/design/modules.md 2장
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol

import numpy as np

from vision_inspection.domain.history import HistoryFilter, HistoryRow
from vision_inspection.domain.models import Result
from vision_inspection.domain.usb import UsbResult

CONNECTED = "connected"
CONNECTING = "connecting"
DISCONNECTED = "disconnected"
STOPPED = "stopped"


@dataclass(frozen=True)
class CameraView:
    """카메라 1대의 화면 표시용 정보. state 는 위의 네 가지 문자열 중 하나."""

    state: str
    image: np.ndarray | None


@dataclass(frozen=True)
class StatusInfo:
    """상태 표시줄에 보여줄 정보."""

    db_connected: bool | None  # None: 아직 확인 전
    pending: int  # DB 로 못 보낸 기록 수
    failed: int  # 보관 폴더로 옮겨진 기록 수
    disk_free_gb: float | None
    disk_label: str  # 예: "D:"
    usb_text: str  # 예: "-" 또는 "F: 연결됨"


@dataclass(frozen=True)
class CameraDetail:
    """상태 화면의 카메라 1대 정보."""

    face: int
    state: str
    last_frame_age_s: float | None  # 마지막 프레임이 몇 초 전인지. 한 번도 못 받았으면 None
    reconnects: int | None = None  # 재연결 횟수. 알 수 없으면(샘플 공급원) None


@dataclass(frozen=True)
class DetailedStatus:
    """상태 화면(화면 C)에 보여줄 정보."""

    cameras: tuple[CameraDetail, ...]
    db_connected: bool | None
    db_last_success_at: datetime | None
    db_last_error: str | None
    pending: int
    failed: int
    image_root: str
    disk_free_gb: float | None
    disk_label: str
    usb_text: str
    recent_problems: tuple[str, ...]  # 최근 경고, 오류 로그 줄
    ai_text: str = "사용 안 함"  # AI 모델 상태. '오류: ...' 로 시작하면 문제가 있는 것


class HistoryPort(Protocol):
    """이력 화면이 DB 에 요청하는 일. (구현은 storage/history_repository.py, 연결은 app.py)
    실패하면 domain.history.HistoryError 를 낸다."""

    def search(self, f: HistoryFilter) -> list[HistoryRow]:
        """조건에 맞는 검사 목록."""
        ...

    def face_paths(self, inspection_id: str) -> dict[int, str]:
        """검사 1건의 면별 이미지 상대 경로."""
        ...

    def defect_types(self) -> tuple[tuple[str, str], ...]:
        """사용 중인 불량 유형 (코드, 이름)."""
        ...

    def update_review(self, inspection_id: str, result: Result, defect_type: str | None, note: str | None) -> None:
        """사람 판정을 고친다."""
        ...


class UsbPort(Protocol):
    """상태 화면이 USB 에 요청하는 일. (구현은 storage/usb_export.py, 연결은 app.py)
    시작할 수 없으면 domain.usb.UsbError 를 낸다. progress 는 다른 스레드에서 불린다."""

    def status_text(self) -> str:
        """'-'(설정 없음), 'F: 없음', 'F: 연결됨'."""
        ...

    def backup(self, progress: Callable[[str], None]) -> UsbResult:
        """이미지, 대기열, DB 덤프를 USB 로 백업한다."""
        ...

    def export(self, date_from: date, date_to: date, progress: Callable[[str], None]) -> UsbResult:
        """기간 안의 확정된 검사 이미지와 manifest.csv 를 USB 로 내보낸다."""
        ...

    def cancel(self) -> None:
        """실행 중인 작업을 멈추게 한다."""
        ...
