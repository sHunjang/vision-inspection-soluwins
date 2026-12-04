r"""USB 카메라(UVC, 웹캠 형식) 공급원. 읽기 스레드, 최신 프레임, 끊김 감지, 재연결은 RtspSource 와 똑같이 동작한다.

다른 점은 '연결하는 방법'뿐이다. RTSP 는 주소로 연결하고, USB 는 장치 번호(0, 1, 2 ...)로 연결한다.

알아둘 점
- 장치 번호는 Windows 가 정한 순서다. 카메라를 다른 포트에 꽂거나 다시 꽂으면 번호가 바뀔 수 있다.
  어느 번호가 어느 면인지는 scripts\check_cameras.py 로 확인해서 설정(camera.usb_devices)에 적는다.
- USB 2.0 에서는 한 컨트롤러에 고해상도 카메라 여러 대를 연결하면 대역폭이 모자라 화면이 끊긴다.
  그래서 MJPG(압축) 형식을 요청한다. 5대를 쓸 때는 USB 컨트롤러(포트 묶음)를 나눠서 꽂는 것이 안전하다.
"""

from __future__ import annotations

import sys
from collections.abc import Callable

import cv2

from vision_inspection.camera.rtsp_source import (
    RECONNECT_MAX_SECONDS,
    RECONNECT_MIN_SECONDS,
    STALE_SECONDS,
    CaptureLike,
    RtspSource,
)


def open_usb_capture(index: int, width: int = 0, height: int = 0, fps: int = 0) -> cv2.VideoCapture:
    """USB 카메라를 연다. Windows 는 DirectShow 방식을 쓴다. width, height, fps 가 0 이면 카메라 기본값을 쓴다."""
    backend = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
    capture = cv2.VideoCapture(index, backend)
    if not capture.isOpened():
        return capture
    capture.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))  # 압축 형식: USB 대역폭을 아낀다
    if width > 0 and height > 0:
        capture.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        capture.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    if fps > 0:
        capture.set(cv2.CAP_PROP_FPS, fps)
    capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    return capture


class UsbSource(RtspSource):
    """USB 카메라 1대."""

    _THREAD_PREFIX = "usb-source"

    def __init__(
        self,
        face: int,
        device_index: int,
        width: int = 0,
        height: int = 0,
        fps: int = 0,
        capture_factory: Callable[[int, int, int, int], CaptureLike] = open_usb_capture,
        reconnect_min: float = RECONNECT_MIN_SECONDS,
        reconnect_max: float = RECONNECT_MAX_SECONDS,
        stale_seconds: float = STALE_SECONDS,
    ) -> None:
        """face 는 면 번호, device_index 는 USB 장치 번호. capture_factory 는 테스트에서 바꿔 끼운다."""

        def factory(_target: str) -> CaptureLike:
            """장치 번호와 영상 설정으로 연결한다."""
            return capture_factory(device_index, width, height, fps)

        super().__init__(
            face, str(device_index), f"USB 장치 {device_index}", capture_factory=factory,
            reconnect_min=reconnect_min, reconnect_max=reconnect_max, stale_seconds=stale_seconds,
        )

    def __repr__(self) -> str:
        """안전한 이름."""
        return f"UsbSource(face={self.face}, {self._name})"
