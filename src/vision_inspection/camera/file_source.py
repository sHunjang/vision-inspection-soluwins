"""샘플 영상/이미지를 카메라처럼 공급한다. 카메라 없이 개발하고 테스트하기 위한 공급원.

- 경로가 폴더이면 안의 이미지(jpg, png, bmp)를 이름순으로 돌려가며 보여준다.
- 경로가 이미지 파일이면 그 이미지 한 장을, 영상 파일(avi, mp4 등)이면 처음부터 반복 재생한다.
- 경로가 없거나 열 수 없으면 '연결 끊김'으로 두고 주기적으로 다시 시도한다. (실제 카메라의 재연결을 흉내)
- simulate_outage(True) 로 카메라가 끊긴 상황을 일부러 만들 수 있다. 프레임 갱신이 멈춰 '오래된 프레임' 보호를 시험할 수 있다.
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import cv2
import numpy as np

from vision_inspection.camera.base import Frame, SourceState

logger = logging.getLogger(__name__)

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp"}
VIDEO_SUFFIXES = {".avi", ".mp4", ".mkv", ".mov"}
RECONNECT_INTERVAL_SECONDS = 1.0


def _read_image(path: Path) -> np.ndarray | None:
    """이미지 파일을 읽는다. (cv2.imread 는 Windows 한글 경로에서 실패하므로 바이트로 읽어서 해석)"""
    try:
        data = np.fromfile(path, dtype=np.uint8)
        return cv2.imdecode(data, cv2.IMREAD_COLOR)
    except OSError:
        return None


class FileSource:
    """파일에서 읽은 화면을 일정한 속도로 내보내는 프레임 공급원."""

    def __init__(
        self,
        face: int,
        path: Path,
        fps: float = 10.0,
        reconnect_interval: float = RECONNECT_INTERVAL_SECONDS,
    ) -> None:
        """face 는 면 번호, path 는 폴더/이미지/영상 경로, fps 는 초당 프레임 수."""
        if fps <= 0:
            raise ValueError(f"fps 는 0보다 커야 합니다: {fps}")
        self.face = face
        self._path = path
        self._interval = 1.0 / fps
        self._reconnect_interval = reconnect_interval

        self._lock = threading.Lock()
        self._frame: Frame | None = None
        self._state = SourceState.STOPPED
        self._outage = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

        self._images: list[np.ndarray] = []
        self._capture: cv2.VideoCapture | None = None
        self._index = 0

    # ---------- 외부에서 쓰는 부분 ----------

    @property
    def state(self) -> SourceState:
        """현재 연결 상태."""
        with self._lock:
            return self._state

    def latest_frame(self) -> Frame | None:
        """가장 최근 프레임."""
        with self._lock:
            return self._frame

    def simulate_outage(self, on: bool) -> None:
        """True 이면 카메라가 끊긴 것처럼 프레임 갱신을 멈춘다. False 이면 다시 이어진다."""
        if on:
            self._outage.set()
        else:
            self._outage.clear()

    def start(self) -> None:
        """읽기 스레드를 시작한다. 이미 돌고 있으면 아무것도 하지 않는다."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._set_state(SourceState.CONNECTING)
        self._thread = threading.Thread(target=self._run, name=f"file-source-{self.face}", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """읽기 스레드를 멈추고 파일을 닫는다."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=3.0)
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
            logger.info("면 %d 샘플 공급원 상태: %s", self.face, state.value)

    def _release(self) -> None:
        """열려 있는 영상 파일과 읽어 둔 이미지를 정리한다."""
        if self._capture is not None:
            self._capture.release()
            self._capture = None
        self._images = []
        self._index = 0

    def _open(self) -> bool:
        """경로를 열어 읽을 준비를 한다. 성공하면 True."""
        self._release()
        path = self._path
        if path.is_dir():
            files = sorted(p for p in path.iterdir() if p.suffix.lower() in IMAGE_SUFFIXES)
            images = [img for img in (_read_image(f) for f in files) if img is not None]
            self._images = images
            return bool(images)
        if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES:
            image = _read_image(path)
            self._images = [image] if image is not None else []
            return bool(self._images)
        if path.is_file() and path.suffix.lower() in VIDEO_SUFFIXES:
            capture = cv2.VideoCapture(str(path))
            if capture.isOpened():
                self._capture = capture
                return True
            capture.release()
        return False

    def _next_image(self) -> np.ndarray | None:
        """다음 화면을 만든다. 영상이 끝났으면 처음부터 다시 재생한다. 읽기에 실패하면 None."""
        if self._capture is not None:
            ok, image = self._capture.read()
            if not ok:
                self._capture.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ok, image = self._capture.read()
            return image if ok else None
        image = self._images[self._index % len(self._images)]
        self._index += 1
        return image

    def _publish(self, image: np.ndarray) -> None:
        """새 프레임을 공개한다. 복사본을 읽기 전용으로 만들어서, 받아간 쪽이 실수로 고치지 못하게 한다."""
        copy = image.copy()
        copy.flags.writeable = False
        frame = Frame(image=copy, received_at=time.monotonic(), captured_at=datetime.now(UTC))
        with self._lock:
            self._frame = frame

    def _run(self) -> None:
        """스레드 본체: 열고, 프레임을 내보내고, 문제가 생기면 재연결을 시도한다."""
        opened = False
        while not self._stop.is_set():
            if self._outage.is_set():
                opened = False  # 끊김을 흉내: 갱신을 멈추고 상태를 '끊김'으로
                self._set_state(SourceState.DISCONNECTED)
                self._stop.wait(self._interval)
                continue

            if not opened:
                opened = self._open()
                if not opened:
                    self._set_state(SourceState.DISCONNECTED)
                    self._stop.wait(self._reconnect_interval)
                    continue

            image = self._next_image()
            if image is None:  # 읽기 실패: 파일을 닫고 잠시 뒤 다시 연다 (쉬지 않고 반복하지 않도록 대기)
                opened = False
                self._stop.wait(self._reconnect_interval)
                continue
            self._publish(image)
            self._set_state(SourceState.CONNECTED)
            self._stop.wait(self._interval)
