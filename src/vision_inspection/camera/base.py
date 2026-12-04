"""프레임 공급원이 지켜야 할 약속(인터페이스)과 프레임 데이터.

실제 카메라(RtspSource)와 샘플 영상(FileSource)은 같은 약속을 지키므로, 검사 흐름(core)은 어느 쪽인지 모른 채 쓴다.
설계 근거: docs/design/modules.md 3, 4장
"""

from __future__ import annotations

import enum
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

import numpy as np


class SourceState(enum.Enum):
    """프레임 공급원의 연결 상태."""

    STOPPED = "stopped"  # 시작 전이거나 멈춤
    CONNECTING = "connecting"  # 연결 시도 중
    CONNECTED = "connected"  # 프레임이 들어오는 중
    DISCONNECTED = "disconnected"  # 끊김. 재연결을 계속 시도하는 중


@dataclass(frozen=True)
class Frame:
    """카메라에서 받은 프레임 1장.

    received_at 은 프로그램이 받은 시각(time.monotonic 기준)으로, '이 화면이 얼마나 오래됐는가'를 재는 데 쓴다.
    captured_at 은 기록용 실제 시각(시간대 포함)이다.
    """

    image: np.ndarray
    received_at: float
    captured_at: datetime

    def age_seconds(self, now: float) -> float:
        """now(time.monotonic 기준) 시점에서 이 프레임이 몇 초 지난 것인지."""
        return now - self.received_at


class FrameSource(Protocol):
    """프레임 공급원 1개(카메라 1대에 해당)가 지켜야 할 약속."""

    face: int

    def start(self) -> None:
        """프레임 읽기를 시작한다. 연결이 안 돼도 예외 없이 돌아오고, 안에서 재연결을 계속 시도한다."""
        ...

    def stop(self) -> None:
        """프레임 읽기를 멈추고 자원을 정리한다."""
        ...

    def latest_frame(self) -> Frame | None:
        """가장 최근에 받은 프레임. 한 번도 못 받았으면 None. 오래된 프레임일 수 있으므로 호출하는 쪽이 age 를 확인한다."""
        ...

    @property
    def state(self) -> SourceState:
        """현재 연결 상태."""
        ...
