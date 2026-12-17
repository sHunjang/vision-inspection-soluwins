"""카메라 1대에서 '최신' 프레임 한 장을 읽는다."""
from __future__ import annotations

import logging
import time

import cv2
import numpy as np

from vision_inspection.industrial_camera import Usb3VisionCapture, is_industrial

log = logging.getLogger(__name__)


class CameraError(Exception):
    """카메라를 열지 못했거나 프레임을 읽지 못했을 때."""


RTSP_TIMEOUT_MS = 3000  # IP 카메라 연결과 프레임 읽기를 기다리는 최대 시간(밀리초)


def open_camera(source: int | str) -> cv2.VideoCapture:
    """source로 카메라를 연다. 숫자=USB 웹캠 번호, "usb3v:0"=산업용 USB3 카메라,
    그 밖의 문자열=RTSP 주소 또는 영상 파일."""
    if is_industrial(source):
        cap = Usb3VisionCapture(source)
    elif isinstance(source, str) and source.lower().startswith("rtsp://"):
        # 닿지 않는 IP 카메라를 30초씩 기다리지 않도록 연결과 읽기 제한 시간을 둔다.
        cap = cv2.VideoCapture(source, cv2.CAP_FFMPEG, [
            cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, RTSP_TIMEOUT_MS,
            cv2.CAP_PROP_READ_TIMEOUT_MSEC, RTSP_TIMEOUT_MS])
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
