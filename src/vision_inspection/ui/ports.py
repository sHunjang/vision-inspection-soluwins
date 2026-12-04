"""화면이 바깥(카메라, DB, 디스크)에서 받는 정보의 모양.

화면은 camera, storage 모듈을 직접 import 하지 않는다. 대신 조립하는 쪽(app.py)이 이 모양에 맞춘 함수를 만들어 넣어 준다.
설계 근거: docs/design/modules.md 2장
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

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
