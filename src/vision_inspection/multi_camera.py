"""5면 카메라를 한꺼번에 다룬다. 한 대가 고장 나도 나머지는 계속 동작한다."""
from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from vision_inspection.camera import CameraError, grab_latest, open_camera, save_frame

log = logging.getLogger(__name__)

RETRY_SECONDS = 5.0  # 미리보기에서 연결 실패한 카메라를 다시 시도하는 간격
FACES = ("front", "back", "left", "right", "top")  # 앞, 뒤, 왼쪽, 오른쪽, 위


class CameraSet:
    """면 이름 -> 카메라 연결을 들고 있다가, 동시에 최신 프레임을 찍어 준다."""

    def __init__(self, sources: dict[str, int | str]) -> None:
        """sources: {"front": 0, "back": "rtsp://...", ...}"""
        self.sources = sources
        self.caps: dict[str, object] = {}
        self._retry_at: dict[str, float] = {}  # 연결 실패한 면을 다시 시도할 시각 (미리보기용)
        # 미리보기와 검사 촬영이 같은 카메라를 동시에 읽지 않도록 한 번에 한쪽만 쓰게 한다.
        self._lock = threading.Lock()
        for face in sources:
            self.reconnect(face)

    def reconnect(self, face: str) -> bool:
        """한 면의 카메라를 (다시) 연다. 실패하면 False."""
        try:
            self.caps[face] = open_camera(self.sources[face])
            return True
        except CameraError:
            self.caps.pop(face, None)
            log.error("%s 면 카메라 연결 실패", face)
            return False

    def capture(self, flush: int = 5, backoff: bool = False
                ) -> tuple[dict[str, np.ndarray], dict[str, str]]:
        """모든 면을 동시에 찍는다. (성공한 프레임, 실패한 면과 이유)를 돌려준다.

        flush: 버리고 읽을 프레임 수. 검사는 5(확실히 최신), 미리보기는 1(빠르게).
        backoff: True 면 연결에 실패한 면을 RETRY_SECONDS 동안은 다시 열지 않는다. (미리보기가
                 안 되는 카메라를 계속 열려고 시도하느라 느려지는 것을 막는다. 검사 촬영은 항상 시도)
        """
        frames: dict[str, np.ndarray] = {}
        errors: dict[str, str] = {}

        def one(face: str) -> None:
            if face not in self.caps:
                if backoff and time.monotonic() < self._retry_at.get(face, 0.0):
                    errors[face] = "연결 안 됨"
                    return
                if not self.reconnect(face):
                    self._retry_at[face] = time.monotonic() + RETRY_SECONDS
                    errors[face] = "연결 안 됨"
                    return
            try:
                frames[face] = grab_latest(self.caps[face], flush)
            except CameraError as e:
                errors[face] = str(e)
                self.caps.pop(face, None)  # 다음 촬영 때 다시 연결을 시도한다

        with self._lock, ThreadPoolExecutor(max_workers=max(len(self.sources), 1)) as pool:
            list(pool.map(one, self.sources))
        return frames, errors

    def close(self) -> None:
        """모든 카메라를 닫는다."""
        with self._lock:
            for cap in self.caps.values():
                cap.release()
            self.caps.clear()

    def set_sources(self, sources: dict[str, int | str]) -> None:
        """카메라 설정을 바꾸고 모두 다시 연다. (화면에서 카메라를 다시 고른 뒤 사용)"""
        with self._lock:
            for cap in self.caps.values():
                cap.release()
            self.caps.clear()
            self.sources = dict(sources)
            self._retry_at.clear()
            for face in self.sources:
                self.reconnect(face)


def save_set(frames: dict[str, np.ndarray], folder: Path, stamp: str) -> list[Path]:
    """한 번의 촬영 결과를 folder/stamp/<면>.jpg 로 저장한다."""
    return [save_frame(img, folder / stamp, f"{face}.jpg") for face, img in frames.items()]
