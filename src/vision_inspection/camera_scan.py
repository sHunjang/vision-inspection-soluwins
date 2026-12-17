"""이 PC에 연결된 카메라를 찾아 (이름, 설정 값) 목록으로 돌려준다."""
from __future__ import annotations

import logging
import socket
from concurrent.futures import ThreadPoolExecutor

import cv2

log = logging.getLogger(__name__)
MAX_WEBCAMS = 6  # 웹캠은 0번부터 이 개수만큼 열어 본다
RTSP_PORT = 554  # IP 카메라가 영상을 내보내는 포트


def find_industrial() -> list[tuple[str, str]]:
    """산업용 USB3 Vision 카메라. 설정 값은 시리얼 번호로 적어 연결 순서가 바뀌어도 같은 카메라를 쓴다."""
    try:
        from vision_inspection.industrial_camera import _get_harvester

        # 화면에는 설정 파일에 적는 모양(usb3v:0)으로 보이고, 저장되는 값은 시리얼 번호다
        return [(f"usb3v:{i}", f"usb3v:{d.serial_number}")
                for i, d in enumerate(_get_harvester().device_info_list)]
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
                found.append((str(i), i))
        finally:
            cap.release()
    return found


def _local_subnets() -> list[str]:
    """이 PC의 사설 IPv4 주소들의 앞 세 자리. (예: 192.168.1) 카메라가 있을 만한 대역이다."""
    prefixes: list[str] = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            a, b = int(ip.split(".")[0]), int(ip.split(".")[1])
            private = a == 10 or (a == 172 and 16 <= b <= 31) or (a == 192 and b == 168)
            prefix = ip.rsplit(".", 1)[0]
            if private and prefix not in prefixes:
                prefixes.append(prefix)
    except OSError as e:
        log.info("내 IP 주소를 알 수 없음: %s", e)
    return prefixes


def scan_hosts(hosts: list[str], port: int = RTSP_PORT, timeout: float = 0.4) -> list[str]:
    """hosts 중 port 가 열려 있는 주소를 찾는다. (한꺼번에 여럿을 동시에 확인한다)"""
    def check(host: str) -> str | None:
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return host
        except OSError:
            return None

    with ThreadPoolExecutor(max_workers=256) as pool:
        return [h for h in pool.map(check, hosts) if h]


def find_ip_cameras() -> list[tuple[str, str]]:
    """같은 네트워크에서 영상 포트(554)가 열려 있는 IP 카메라를 찾는다. 설정 값은 IP 주소 하나다."""
    mine = set()
    try:
        mine = {i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
    except OSError:
        pass
    hosts = [f"{p}.{n}" for p in _local_subnets() for n in range(1, 255) if f"{p}.{n}" not in mine]
    found = sorted(scan_hosts(hosts), key=lambda ip: tuple(int(x) for x in ip.split(".")))
    return [(ip, ip) for ip in found]


def list_cameras() -> list[tuple[str, int | str]]:
    """연결된 카메라 전부. 산업용 카메라가 앞에 오고, IP 카메라가 맨 뒤에 온다."""
    return [*find_industrial(), *find_webcams(), *find_ip_cameras()]
