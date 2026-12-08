"""이 PC에 연결된 카메라를 찾아 (이름, 설정 값) 목록으로 돌려준다."""
from __future__ import annotations

import logging

import cv2

log = logging.getLogger(__name__)
MAX_WEBCAMS = 6  # 웹캠은 0번부터 이 개수만큼 열어 본다


def find_industrial() -> list[tuple[str, str]]:
    """산업용 USB3 Vision 카메라. 설정 값은 시리얼 번호로 적어 연결 순서가 바뀌어도 같은 카메라를 쓴다."""
    try:
        from vision_inspection.industrial_camera import _get_harvester

        return [(f"{d.model}  (시리얼 {d.serial_number})", f"usb3v:{d.serial_number}")
                for d in _get_harvester().device_info_list]
    except Exception as e:  # noqa: BLE001  (SDK 가 없거나 카메라가 없는 것은 오류가 아니다)
        log.info("산업용 카메라 검색 결과 없음: %s", e)
        return []


def find_webcams(count: int = MAX_WEBCAMS) -> list[tuple[str, int]]:
    """열리는 USB 웹캠(UVC) 번호를 찾는다. 다른 프로그램이 쓰는 카메라는 열리지 않아 빠진다."""
    found = []
    for i in range(count):
        cap = cv2.VideoCapture(i, cv2.CAP_DSHOW)
        try:
            if cap.isOpened():
                found.append((f"USB 웹캠 {i}번", i))
        finally:
            cap.release()
    return found


def list_cameras() -> list[tuple[str, int | str]]:
    """연결된 카메라 전부. 산업용 카메라가 앞에 온다."""
    return [*find_industrial(), *find_webcams()]
