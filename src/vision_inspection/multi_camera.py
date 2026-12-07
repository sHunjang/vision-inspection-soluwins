"""5면 카메라를 한꺼번에 다룬다. 한 대가 고장 나도 나머지는 계속 동작한다."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from vision_inspection.camera import CameraError, grab_latest, open_camera, save_frame

log = logging.getLogger(__name__)

FACES = ("front", "back", "left", "right", "top")  # 앞, 뒤, 왼쪽, 오른쪽, 위


class CameraSet:
    """면 이름 -> 카메라 연결을 들고 있다가, 동시에 최신 프레임을 찍어 준다."""

    def __init__(self, sources: dict[str, int | str]) -> None:
        """sources: {"front": 0, "back": "rtsp://...", ...}"""
        self.sources = sources
        self.caps: dict[str, object] = {}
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

    def capture(self) -> tuple[dict[str, np.ndarray], dict[str, str]]:
        """모든 면을 동시에 찍는다. (성공한 프레임, 실패한 면과 이유)를 돌려준다."""
        frames: dict[str, np.ndarray] = {}
        errors: dict[str, str] = {}

        def one(face: str) -> None:
            if face not in self.caps and not self.reconnect(face):
                errors[face] = "연결 안 됨"
                return
            try:
                frames[face] = grab_latest(self.caps[face])
            except CameraError as e:
                errors[face] = str(e)
                self.caps.pop(face, None)  # 다음 촬영 때 다시 연결을 시도한다

        with ThreadPoolExecutor(max_workers=max(len(self.sources), 1)) as pool:
            list(pool.map(one, self.sources))
        return frames, errors

    def close(self) -> None:
        """모든 카메라를 닫는다."""
        for cap in self.caps.values():
            cap.release()
        self.caps.clear()


def save_set(frames: dict[str, np.ndarray], folder: Path, stamp: str) -> list[Path]:
    """한 번의 촬영 결과를 folder/stamp/<면>.jpg 로 저장한다."""
    return [save_frame(img, folder / stamp, f"{face}.jpg") for face, img in frames.items()]
