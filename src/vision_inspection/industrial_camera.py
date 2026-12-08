"""USB3 Vision 산업용 카메라(예: FLIR/Teledyne Blackfly S)를 읽는다.

일반 웹캠이 아니라서 OpenCV 로는 열 수 없다. 카메라 SDK(Spinnaker)가 설치하는 GenTL 파일을
Harvester 라이브러리로 열고, cv2.VideoCapture 와 같은 모양(isOpened/read/set/release)으로
감싸서 camera.py 의 나머지 코드가 그대로 쓰게 한다.

설정에서는 "usb3v:0"(0번째 카메라) 또는 "usb3v:시리얼번호" 로 적는다.
"""
from __future__ import annotations

import logging
import os
import time
from pathlib import Path

import cv2
import numpy as np

log = logging.getLogger(__name__)

PREFIX = "usb3v:"
RESET_WAIT = 6.0      # 카메라 재부팅 후 다시 나타나기를 기다리는 시간(초)
FETCH_TIMEOUT = 3.0  # 프레임이 이 시간(초) 안에 안 오면 읽기 실패

# Bayer 형식 -> OpenCV 변환 코드 (OpenCV 는 이름의 앞뒤 글자 순서가 반대다)
_BAYER = {
    "BayerRG8": cv2.COLOR_BayerBG2BGR, "BayerBG8": cv2.COLOR_BayerRG2BGR,
    "BayerGR8": cv2.COLOR_BayerGB2BGR, "BayerGB8": cv2.COLOR_BayerGR2BGR,
}
_harvester = None  # 카메라 여러 대가 하나를 같이 쓴다


def is_industrial(source: object) -> bool:
    """설정 값이 산업용 카메라 표기("usb3v:...")인지."""
    return isinstance(source, str) and source.startswith(PREFIX)


def find_cti() -> Path | None:
    """GenTL 파일(.cti)을 찾는다. 환경변수 GENICAM_GENTL64_PATH 를 먼저, 없으면 Spinnaker 기본 위치."""
    folders = [Path(p) for p in os.environ.get("GENICAM_GENTL64_PATH", "").split(os.pathsep) if p]
    for base in (r"C:\Program Files\Teledyne\Spinnaker", r"C:\Program Files\FLIR Systems\Spinnaker"):
        folders += [Path(base) / "cti64" / "vs2015", Path(base) / "cti64"]
    for f in folders:
        files = sorted(f.glob("*.cti")) if f.is_dir() else []
        if files:
            return files[0]
    return None


def _get_harvester():
    global _harvester
    if _harvester is None:
        from harvesters.core import Harvester  # 필요할 때만 불러온다 (웹캠만 쓰면 없어도 된다)

        cti = find_cti()
        if cti is None:
            raise RuntimeError("GenTL 파일(.cti)을 찾을 수 없습니다. Spinnaker SDK 를 설치하세요.")
        h = Harvester()
        h.add_file(str(cti))
        _harvester = h
    _harvester.update()  # 연결된 카메라 목록 새로 읽기
    return _harvester


def convert_to_bgr(data: np.ndarray, pixel_format: str, width: int, height: int) -> np.ndarray:
    """카메라 원본 데이터를 BGR 사진으로 바꾼다. 모르는 형식이면 ValueError."""
    if pixel_format in ("BGR8", "RGB8"):
        img = data.reshape(height, width, 3)
        return img.copy() if pixel_format == "BGR8" else cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
    if pixel_format == "Mono8":
        return cv2.cvtColor(data.reshape(height, width), cv2.COLOR_GRAY2BGR)
    if pixel_format in _BAYER:
        return cv2.cvtColor(data.reshape(height, width), _BAYER[pixel_format])
    raise ValueError(f"지원하지 않는 픽셀 형식: {pixel_format}")


class Usb3VisionCapture:
    """cv2.VideoCapture 처럼 쓰는 USB3 Vision 카메라 1대."""

    def __init__(self, source: str) -> None:
        self._ia = None
        key = source[len(PREFIX):].strip()
        try:
            if not self._open(key):
                # 프로그램이 강제로 꺼지면 카메라가 촬영 상태로 굳어 설정을 못 바꾼다. 한 번 초기화한다.
                log.warning("산업용 카메라가 이전 촬영 상태로 굳어 있어 초기화합니다: %s", source)
                self._reset()
                time.sleep(RESET_WAIT)
                if not self._open(key):
                    raise RuntimeError("초기화 후에도 카메라를 쓸 수 없습니다")
        except Exception as e:  # noqa: BLE001  (목록에 없음, SDK 없음 등 모두 '열 수 없음')
            log.error("산업용 카메라를 열 수 없습니다: %s (%s) - SpinView 나 다른 검사 프로그램이 "
                      "카메라를 쓰고 있는지 확인하세요", source, e)
            self.release()

    def _open(self, key: str) -> bool:
        """카메라를 열고 촬영을 시작한다. 이전 촬영 상태로 굳어 있어 설정을 못 바꾸면 False."""
        h = _get_harvester()
        infos = h.device_info_list
        if key.isdigit() and int(key) < len(infos):
            index = int(key)
        else:
            index = next(i for i, d in enumerate(infos) if d.serial_number == key)
        self._ia = h.create(index)
        node = self._ia.remote_device.node_map
        try:
            if "BGR8" in node.PixelFormat.symbolics:  # 카메라가 색 변환까지 해 주면 그것을 쓴다
                node.PixelFormat.value = "BGR8"
        except Exception as e:  # noqa: BLE001  (촬영 중인 카메라는 설정을 바꿀 수 없다)
            log.warning("픽셀 형식을 바꾸지 못했습니다: %s", e)
            return False
        self._ia.start()
        log.info("산업용 카메라 연결: %s (%s)", infos[index].model, infos[index].serial_number)
        return True

    def _reset(self) -> None:
        """카메라를 재부팅(DeviceReset)한다. 몇 초 뒤 다시 나타난다.

        재부팅되는 카메라의 연결은 닫지 않고 버린다. (사라진 장치를 닫으려 하면 프로그램이 죽는다)
        """
        try:
            self._ia.remote_device.node_map.DeviceReset.execute()
        except Exception as e:  # noqa: BLE001
            log.warning("DeviceReset 실패: %s", e)
        self._ia = None

    def isOpened(self) -> bool:
        return self._ia is not None

    def read(self) -> tuple[bool, np.ndarray | None]:
        """가장 최근에 찍힌 프레임 한 장. 실패하면 (False, None)."""
        if self._ia is None:
            return False, None
        try:
            with self._ia.fetch(timeout=FETCH_TIMEOUT) as buf:
                c = buf.payload.components[0]
                fmt = self._ia.remote_device.node_map.PixelFormat.value
                return True, convert_to_bgr(c.data, fmt, c.width, c.height)
        except Exception as e:  # noqa: BLE001  (케이블 빠짐 등 어떤 오류든 읽기 실패로 처리)
            log.error("산업용 카메라 프레임 읽기 실패: %s", e)
            return False, None

    def set(self, prop: int, value: float) -> bool:
        """cv2 와 호환용. 아무것도 하지 않는다."""
        return False

    def release(self) -> None:
        ia, self._ia = self._ia, None
        if ia is not None:
            try:
                ia.stop()
                ia.destroy()
            except Exception as e:  # noqa: BLE001
                log.warning("산업용 카메라 닫기 오류: %s", e)
