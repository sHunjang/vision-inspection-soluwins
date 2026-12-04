"""실제 IP 카메라(RTSP)에서 프레임을 받는 공급원. (설계: docs/design/modules.md 3, 4장)

RTSP 는 프레임이 버퍼에 쌓여 '지연된 화면'을 읽기 쉽다. 그래서 다음을 지킨다.
- 읽기 스레드가 쉬지 않고 계속 읽어서 버퍼를 비우고, 가장 최근 1장만 보관한다. (촬영은 그 최신 프레임만 쓴다)
- 프레임마다 '받은 시각'을 붙인다. 촬영 담당(CameraManager)이 너무 오래된 프레임을 거부한다.
- 읽기가 멈춰도(네트워크 단절 등) 일정 시간 새 프레임이 없으면 '끊김'으로 보고한다.
- 끊기면 간격을 점점 늘려 가며 재연결한다. 한 대의 문제가 다른 카메라에 영향을 주지 않는다.

보안: 카메라 계정과 비밀번호는 접속 주소(URL) 안에만 있고, 로그와 화면에는 주소에서 계정 부분을 뺀 형태만 쓴다.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Protocol
from urllib.parse import quote

import cv2
import numpy as np

from vision_inspection.camera.base import Frame, SourceState

logger = logging.getLogger(__name__)

RECONNECT_MIN_SECONDS = 1.0
RECONNECT_MAX_SECONDS = 10.0
STALE_SECONDS = 3.0  # 이 시간 동안 새 프레임이 없으면 끊김으로 본다
# FFmpeg 옵션: 영상은 TCP 로 받고(패킷 유실이 적다), 연결과 읽기가 5초 안에 안 되면 포기한다. (마이크로초 단위)
FFMPEG_OPTIONS = "rtsp_transport;tcp|stimeout;5000000"


class CaptureLike(Protocol):
    """cv2.VideoCapture 와 같은 모양의 읽기 도구. 테스트에서는 가짜로 바꿔 끼운다."""

    def isOpened(self) -> bool:
        """연결되어 있는지."""
        ...

    def read(self) -> tuple[bool, np.ndarray | None]:
        """프레임 1장을 읽는다. 실패하면 (False, None)."""
        ...

    def release(self) -> None:
        """연결을 닫는다."""
        ...


def build_rtsp_url(username: str, password: str, host: str, port: int, path: str) -> str:
    """접속 주소를 만든다. 계정과 비밀번호의 특수문자(@, :, / 등)는 주소 규칙에 맞게 바꾼다."""
    path = path if path.startswith("/") else f"/{path}"
    auth = f"{quote(username, safe='')}:{quote(password, safe='')}@" if username else ""
    return f"rtsp://{auth}{host}:{port}{path}"


def open_capture(url: str) -> cv2.VideoCapture:
    """OpenCV(FFmpeg)로 RTSP 주소를 연다. 최신 프레임 위주로 받도록 버퍼를 최소로 둔다."""
    os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", FFMPEG_OPTIONS)
    capture = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
    capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    return capture


class RtspSource:
    """RTSP 카메라 1대. start() 로 읽기 스레드를 시작하고 stop() 으로 끝낸다. (USB 카메라 UsbSource 가 이 동작을 그대로 물려받는다)"""

    _THREAD_PREFIX = "rtsp-source"

    def __init__(
        self,
        face: int,
        url: str,
        display_name: str,
        capture_factory: Callable[[str], CaptureLike] = open_capture,
        reconnect_min: float = RECONNECT_MIN_SECONDS,
        reconnect_max: float = RECONNECT_MAX_SECONDS,
        stale_seconds: float = STALE_SECONDS,
    ) -> None:
        """face 는 면 번호, url 은 계정이 들어 있는 접속 주소, display_name 은 로그에 쓸 안전한 이름(계정 없는 주소).
        capture_factory 는 주소를 받아 읽기 도구를 만드는 함수(테스트용으로 바꿀 수 있다)."""
        self.face = face
        self._url = url
        self._name = display_name
        self._factory = capture_factory
        self._reconnect_min = reconnect_min
        self._reconnect_max = reconnect_max
        self._stale = stale_seconds

        self._lock = threading.Lock()
        self._frame: Frame | None = None
        self._state = SourceState.STOPPED
        self._reconnects = 0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._capture: CaptureLike | None = None

    def __repr__(self) -> str:
        """계정이 보이지 않도록 안전한 이름만 보여준다."""
        return f"RtspSource(face={self.face}, {self._name})"

    # ---------- 외부에서 쓰는 부분 ----------

    @property
    def state(self) -> SourceState:
        """현재 연결 상태. 연결됨이라도 새 프레임이 오래 없으면 끊김으로 알린다. (읽기가 멈춘 경우를 잡기 위해)"""
        with self._lock:
            state, frame = self._state, self._frame
        if state is SourceState.CONNECTED and frame is not None and time.monotonic() - frame.received_at > self._stale:
            return SourceState.DISCONNECTED
        return state

    @property
    def reconnect_count(self) -> int:
        """연결이 끊겨서 다시 연결을 시도한 횟수. (상태 화면용)"""
        with self._lock:
            return self._reconnects

    def latest_frame(self) -> Frame | None:
        """가장 최근 프레임."""
        with self._lock:
            return self._frame

    def start(self) -> None:
        """읽기 스레드를 시작한다. 연결이 안 돼도 바로 돌아오고, 안에서 재연결을 계속 시도한다."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._set_state(SourceState.CONNECTING)
        self._thread = threading.Thread(target=self._run, name=f"{self._THREAD_PREFIX}-{self.face}", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """읽기 스레드를 멈추고 연결을 닫는다. 읽기가 막혀 있어 스레드가 끝나지 않으면 기다리지 않고 넘어간다."""
        self._stop.set()
        thread = self._thread
        if thread is not None:
            thread.join(timeout=3.0)
            if thread.is_alive():
                logger.warning("면 %d 카메라 읽기 스레드가 제때 끝나지 않았습니다 (%s)", self.face, self._name)
            self._thread = None
        self._release()
        self._set_state(SourceState.STOPPED)

    # ---------- 내부 ----------

    def _set_state(self, state: SourceState) -> None:
        """상태를 바꾸고, 바뀌었으면 로그를 남긴다."""
        with self._lock:
            changed = self._state != state
            self._state = state
        if changed:
            logger.info("면 %d 카메라 상태: %s (%s)", self.face, state.value, self._name)

    def _release(self) -> None:
        """열린 연결을 닫는다. 닫는 중 오류가 나도 무시한다."""
        capture, self._capture = self._capture, None
        if capture is not None:
            try:
                capture.release()
            except Exception:
                logger.exception("면 %d 카메라 연결 닫기 실패 (%s)", self.face, self._name)

    def _open(self) -> bool:
        """카메라에 연결한다. 성공하면 True. 어떤 오류도 밖으로 내지 않는다."""
        try:
            capture = self._factory(self._url)
        except Exception:
            logger.exception("면 %d 카메라 연결 중 오류 (%s)", self.face, self._name)
            return False
        if not capture.isOpened():
            try:
                capture.release()
            except Exception:
                logger.exception("면 %d 카메라 연결 닫기 실패 (%s)", self.face, self._name)
            return False
        self._capture = capture
        return True

    def _publish(self, image: np.ndarray) -> None:
        """새 프레임을 공개한다. 복사본을 읽기 전용으로 만들어서, 받아간 쪽이 실수로 고치지 못하게 한다."""
        copy = np.array(image, copy=True)
        copy.flags.writeable = False
        frame = Frame(image=copy, received_at=time.monotonic(), captured_at=datetime.now(UTC))
        with self._lock:
            self._frame = frame
            self._state = SourceState.CONNECTED

    def _run(self) -> None:
        """스레드 본체: 연결하고, 쉬지 않고 읽어 최신 1장만 남기고, 끊기면 간격을 늘려 가며 다시 연결한다."""
        delay = self._reconnect_min
        ever_connected = False
        while not self._stop.is_set():
            if not self._open():
                self._set_state(SourceState.DISCONNECTED)
                self._stop.wait(delay)
                delay = min(delay * 2, self._reconnect_max)
                continue
            if ever_connected:
                with self._lock:
                    self._reconnects += 1
            ever_connected = True
            delay = self._reconnect_min
            self._read_until_failure()
            self._release()
            if not self._stop.is_set():
                self._set_state(SourceState.DISCONNECTED)
                logger.warning("면 %d 카메라 연결이 끊겼습니다. 다시 연결합니다 (%s)", self.face, self._name)
                self._stop.wait(delay)

    def _read_until_failure(self) -> None:
        """읽기에 실패할 때까지 프레임을 계속 읽는다. 읽는 즉시 버려서 쌓인 프레임이 없게 한다."""
        capture = self._capture
        while capture is not None and not self._stop.is_set():
            try:
                ok, image = capture.read()
            except Exception:
                logger.exception("면 %d 카메라 읽기 오류 (%s)", self.face, self._name)
                return
            if not ok or image is None:
                return
            self._publish(image)
