"""5면 카메라를 한꺼번에 다룬다. 한 대가 고장 나도 나머지는 계속 동작한다."""
from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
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
        self._face_locks: dict[str, threading.Lock] = {}  # 면마다 한 개. 미리보기가 면별로 따로 읽을 때 쓴다
        self._generation = 0  # close()/set_sources() 때 올린다. 열고 있던 연결이 낡았는지 알아보는 표시
        self._connecting: dict[str, threading.Thread] = {}  # 배경에서 연결 중인 면
        # 여기서는 카메라를 열지 않는다. 닿지 않는 카메라를 기다리느라 프로그램 시작이 멈추지 않도록,
        # 미리보기나 첫 촬영 때 연결한다.

    def reconnect(self, face: str) -> bool:
        """한 면의 카메라를 (다시) 연다. 실패하면 False."""
        gen = self._generation
        try:
            cap = open_camera(self.sources[face])
        except CameraError:
            self.caps.pop(face, None)
            log.error("%s 면 카메라 연결 실패", face)
            return False
        if gen != self._generation:  # 여는 동안 카메라를 닫거나 바꿨으면 낡은 연결이니 버린다
            cap.release()
            return False
        self.caps[face] = cap
        return True

    def _connect_task(self, face: str) -> None:
        """배경 스레드에서 한 면을 연다. 실패하면 잠시 뒤에 다시 시도하도록 시각을 적어 둔다."""
        try:
            ok = self.reconnect(face)
        except Exception:  # 어떤 오류든 스레드가 조용히 죽지 않고 로그를 남기게
            log.exception("%s 면 카메라 연결 중 오류", face)
            ok = False
        if not ok:
            self._retry_at[face] = time.monotonic() + RETRY_SECONDS

    def _start_connect(self, face: str) -> threading.Thread:
        """face 를 배경에서 연결하기 시작한다. 이미 연결 중이면 그 스레드를 돌려준다."""
        t = self._connecting.get(face)
        if t is None or not t.is_alive():
            t = threading.Thread(target=self._connect_task, args=(face,), daemon=True)
            self._connecting[face] = t
            t.start()
        return t

    def _face_lock(self, face: str) -> threading.Lock:
        """면마다 하나씩 있는 자물쇠. 한 면의 카메라를 두 곳에서 동시에 읽거나 닫지 않게 한다."""
        return self._face_locks.setdefault(face, threading.Lock())

    @contextmanager
    def _all_faces_locked(self):
        """모든 면의 읽기가 끝나기를 기다렸다가 새 읽기를 막는다. (카메라를 닫거나 바꿀 때)"""
        locks = [self._face_lock(f) for f in sorted({*FACES, *self._face_locks})]
        for lock in locks:
            lock.acquire()
        try:
            yield
        finally:
            for lock in reversed(locks):
                lock.release()

    def _grab(self, face: str, flush: int, backoff: bool, process
              ) -> tuple[np.ndarray | None, str | None]:
        """한 면의 최신 사진 한 장. (사진, None) 또는 (None, 실패 이유)."""
        with self._face_lock(face):
            if face not in self.sources:
                return None, "카메라 없음"
            if face not in self.caps:
                if backoff:
                    # 미리보기: 연결은 배경에서 하고 기다리지 않는다. (끊긴 카메라 하나 때문에 나머지 화면이 멈추지 않게)
                    if time.monotonic() >= self._retry_at.get(face, 0.0):
                        self._start_connect(face)
                    t = self._connecting.get(face)
                    return None, "연결 중..." if t is not None and t.is_alive() else "연결 안 됨"
                t = self._connecting.get(face)
                if t is not None:
                    t.join()  # 이미 연결 중이면 끝나기를 기다린다. (같은 카메라를 두 번 열지 않게)
                if face not in self.caps and not self.reconnect(face):
                    self._retry_at[face] = time.monotonic() + RETRY_SECONDS
                    return None, "연결 안 됨"
            try:
                img = grab_latest(self.caps[face], flush)
            except CameraError as e:
                cap = self.caps.pop(face, None)  # 다음 촬영 때 다시 연결을 시도한다
                if cap is not None:
                    cap.release()
                return None, str(e)
            return (process(img) if process is not None else img), None

    def capture_face(self, face: str, flush: int = 1, process=None
                     ) -> tuple[np.ndarray | None, str | None]:
        """미리보기용: 한 면만 따로 찍는다. 다른 면을 기다리지 않는다. (사진, 실패 이유)"""
        return self._grab(face, flush, True, process)

    def capture(self, flush: int = 5, backoff: bool = False, process=None
                ) -> tuple[dict[str, np.ndarray], dict[str, str]]:
        """모든 면을 동시에 찍는다. (성공한 프레임, 실패한 면과 이유)를 돌려준다.

        flush: 버리고 읽을 프레임 수. 검사는 5(확실히 최신), 미리보기는 1(빠르게).
        backoff: True 면 연결에 실패한 면을 RETRY_SECONDS 동안은 다시 열지 않는다. (미리보기가
                 안 되는 카메라를 계속 열려고 시도하느라 느려지는 것을 막는다. 검사 촬영은 항상 시도)
        process: 찍은 사진마다 거치는 함수. 면마다 따로 도는 스레드 안에서 실행되어 병렬로 처리된다.
        """
        frames: dict[str, np.ndarray] = {}
        errors: dict[str, str] = {}

        def one(face: str) -> None:
            img, err = self._grab(face, flush, backoff, process)
            if img is not None:
                frames[face] = img
            else:
                errors[face] = err or "연결 안 됨"

        with self._lock, ThreadPoolExecutor(max_workers=max(len(self.sources), 1)) as pool:
            list(pool.map(one, self.sources))
        return frames, errors

    def close(self) -> None:
        """모든 카메라를 닫는다."""
        with self._lock, self._all_faces_locked():
            self._generation += 1
            for cap in self.caps.values():
                cap.release()
            self.caps.clear()

    def set_sources(self, sources: dict[str, int | str]) -> None:
        """카메라 설정을 바꾼다. 연결은 다음 미리보기나 촬영 때 새로 한다. (화면에서 카메라를 다시 고른 뒤 사용)"""
        with self._lock, self._all_faces_locked():
            self._generation += 1
            for cap in self.caps.values():
                cap.release()
            self.caps.clear()
            self.sources = dict(sources)
            self._retry_at.clear()
            self._connecting = {}


def save_set(frames: dict[str, np.ndarray], folder: Path, stamp: str) -> list[Path]:
    """한 번의 촬영 결과를 folder/stamp/<면>.jpg 로 저장한다."""
    return [save_frame(img, folder / stamp, f"{face}.jpg") for face, img in frames.items()]
