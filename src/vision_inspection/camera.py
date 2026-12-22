"""카메라 1대에서 '최신' 프레임 한 장을 읽는다."""
from __future__ import annotations

import logging
import threading
import time

import cv2
import numpy as np

from vision_inspection.industrial_camera import Usb3VisionCapture, is_industrial

log = logging.getLogger(__name__)
IP_CAMERA_PATH = "/stream1"  # IP 주소만 적었을 때 붙이는 영상 경로 (시험한 IP 카메라의 고해상도 영상)
RTSP_TIMEOUT_MS = 3000  # IP 카메라 연결과 프레임 읽기를 기다리는 최대 시간(밀리초)


class CameraError(Exception):
    """카메라를 열지 못했거나 프레임을 읽지 못했을 때."""


class LatestFrameReader:
    """카메라(IP 카메라, 산업용 USB3 카메라)를 배경 스레드에서 계속 읽어, 가장 최신 프레임 한 장만 들고 있는다.

    카메라가 보내는 속도(초당 25~38장)보다 느리게 읽으면 오래된 사진이 쌓여서 화면이 늦게 나온다. 이 클래스는 쌓이지 않게 항상 읽어 버리고, read() 는 아직 돌려주지 않은 가장 새
    프레임이 올 때까지 기다렸다가 돌려준다. cv2.VideoCapture 처럼 쓸 수 있다.
    """

    def __init__(self, cap: cv2.VideoCapture, timeout: float = RTSP_TIMEOUT_MS / 1000) -> None:
        self._cap = cap
        self._timeout = timeout
        self._cond = threading.Condition()
        self._frame: np.ndarray | None = None
        self._seq = 0        # 지금까지 받은 프레임 수
        self._taken = 0      # read() 가 가져간 마지막 프레임 번호
        self._stopped = False
        self._failed = False
        self._thread = threading.Thread(target=self._run, daemon=True)
        if cap.isOpened():
            self._thread.start()

    def _run(self) -> None:
        """멈추라고 할 때까지 프레임을 계속 읽는다. 읽기에 실패하면 실패로 표시하고 끝낸다."""
        while not self._stopped:
            ok, frame = self._cap.read()
            with self._cond:
                if not ok:
                    self._failed = True
                    self._cond.notify_all()
                    return
                self._frame, self._seq = frame, self._seq + 1
                self._cond.notify_all()

    def isOpened(self) -> bool:
        """열려 있는지."""
        return self._cap.isOpened() and not self._failed

    def set(self, prop: int, value: float) -> bool:
        """VideoCapture 와 모양을 맞추기 위한 자리. 하는 일은 없다."""
        return False

    def read(self) -> tuple[bool, np.ndarray | None]:
        """아직 가져가지 않은 가장 최신 프레임을 돌려준다. 시간 안에 새 프레임이 없으면 실패."""
        with self._cond:
            self._cond.wait_for(lambda: self._seq > self._taken or self._failed or self._stopped,
                                self._timeout)
            if self._seq > self._taken:
                self._taken = self._seq
                return True, self._frame
        return False, None

    def release(self) -> None:
        """읽기를 멈추고 카메라를 닫는다."""
        self._stopped = True
        with self._cond:
            self._cond.notify_all()
        if self._thread.is_alive():
            self._thread.join(timeout=self._timeout + 1)
        self._cap.release()


def rtsp_url(source: int | str) -> int | str:
    """IP 주소만 적힌 것(예: 192.168.1.41)은 RTSP 주소로 바꿔 준다. 그 밖의 값은 그대로 돌려준다."""
    if isinstance(source, str) and is_ip_address(source.strip()):
        return f"rtsp://{source.strip()}:554{IP_CAMERA_PATH}"
    return source


def is_ip_address(text: str) -> bool:
    """'192.168.1.41' 처럼 IPv4 주소 모양인지."""
    parts = text.split(".")
    return len(parts) == 4 and all(p.isdigit() and 0 <= int(p) <= 255 for p in parts)


def open_camera(source: int | str) -> cv2.VideoCapture:
    """source로 카메라를 연다. 숫자=USB 웹캠 번호, "usb3v:0"=산업용 USB3 카메라,
    그 밖의 문자열=RTSP 주소 또는 영상 파일."""
    source = rtsp_url(source)
    if is_industrial(source):
        cap = LatestFrameReader(Usb3VisionCapture(source))
    elif isinstance(source, str) and source.lower().startswith("rtsp://"):
        # 닿지 않는 IP 카메라를 30초씩 기다리지 않도록 연결과 읽기 제한 시간을 둔다.
        cap = LatestFrameReader(cv2.VideoCapture(source, cv2.CAP_FFMPEG, [
            cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, RTSP_TIMEOUT_MS,
            cv2.CAP_PROP_READ_TIMEOUT_MSEC, RTSP_TIMEOUT_MS]))
    else:
        cap = cv2.VideoCapture(source)
    if not cap.isOpened():
        log.error("카메라를 열 수 없습니다: %s", _hide_password(source))
        raise CameraError("카메라를 열 수 없습니다")
    # 내부 버퍼를 줄여서 오래된 프레임이 쌓이는 것을 막는다.
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    return cap


def grab_latest(cap: cv2.VideoCapture, flush: int = 5) -> np.ndarray:
    """버퍼에 쌓인 프레임을 몇 장 버리고 가장 최신 프레임을 돌려준다."""
    frame = None
    for _ in range(max(flush, 1)):
        ok, img = cap.read()
        if not ok:
            # 영상 파일(시험용)은 끝에 닿으면 처음으로 돌려서 계속 읽는다. 진짜 카메라에는 영향 없다.
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ok, img = cap.read()
        if ok:
            frame = img
    if frame is None:
        log.error("프레임을 읽지 못했습니다")
        raise CameraError("프레임을 읽지 못했습니다")
    return frame


def save_frame(frame: np.ndarray, folder, name: str | None = None):
    """프레임을 jpg로 저장하고 경로를 돌려준다. (한글 경로도 되도록 imencode 사용)"""
    from pathlib import Path

    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    name = name or time.strftime("%Y%m%d_%H%M%S") + ".jpg"
    ok, buf = cv2.imencode(".jpg", frame)
    if not ok:
        log.error("이미지 인코딩 실패")
        raise CameraError("이미지 저장 실패")
    path = folder / name
    path.write_bytes(buf.tobytes())
    log.info("저장: %s", path)
    return path


def _hide_password(source: int | str) -> str:
    """로그에 비밀번호가 찍히지 않게 rtsp://user:pw@ 부분을 가린다."""
    s = str(source)
    if "@" in s and "://" in s:
        return s.split("://")[0] + "://***@" + s.split("@", 1)[1]
    return s
