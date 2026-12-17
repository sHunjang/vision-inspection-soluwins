"""카메라 선택 부분 테스트: 설정 저장, 선택 창 결과, 설정 바꾸기."""
import numpy as np
import yaml
from PySide6.QtWidgets import QApplication

from vision_inspection.camera_dialog import NONE_TEXT, CameraDialog
from vision_inspection.config import save_cameras
from vision_inspection.multi_camera import CameraSet

app = QApplication.instance() or QApplication([])


def test_save_cameras_keeps_other_keys(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("cameras: {front: 0}\nproducts: [제품A]\n", encoding="utf-8")
    save_cameras(p, {"front": "usb3v:123", "top": 2})
    cfg = yaml.safe_load(p.read_text(encoding="utf-8"))
    assert cfg["cameras"] == {"front": "usb3v:123", "top": 2} and cfg["products"] == ["제품A"]


def test_dialog_returns_choices_and_hides_password():
    found = [("Blackfly S (시리얼 1)", "usb3v:1"), ("USB 웹캠 0번", 0)]
    rtsp = "rtsp://admin:secret@10.0.0.5/s"
    d = CameraDialog({"front": "usb3v:1", "back": rtsp, "left": 0}, found)
    assert d.combos["front"].currentText().startswith("Blackfly")
    assert "secret" not in d.combos["back"].currentText()
    assert d.combos["right"].currentText() == NONE_TEXT
    d.combos["top"].setCurrentText("3")  # 직접 입력한 숫자는 웹캠 번호
    assert d.sources() == {"front": "usb3v:1", "back": rtsp, "left": 0, "top": 3}


def test_set_sources_reconnects(tmp_path):
    import cv2
    video = tmp_path / "v.avi"
    w = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"MJPG"), 5, (64, 48))
    for _ in range(10):
        w.write(np.full((48, 64, 3), 120, np.uint8))
    w.release()
    cams = CameraSet({"front": str(video)})
    cams.set_sources({"back": str(video)})
    frames, errors = cams.capture(flush=1)
    assert list(frames) == ["back"] and not errors
    cams.close()


def test_dialog_matches_index_style_industrial_setting():
    found = [("Blackfly S (시리얼 1)", "usb3v:1")]
    d = CameraDialog({"front": "usb3v:0", "back": 5}, found)
    assert d.combos["front"].currentText() == "Blackfly S (시리얼 1)"   # 순서 번호 -> 찾은 카메라
    assert d.combos["back"].currentText() == "5"                      # '현재 설정:' 같은 접두어 없음
    assert d.sources() == {"front": "usb3v:1", "back": 5}


def test_scan_hosts_finds_open_port_only():
    """영상 포트가 열린 주소만 찾는다. (이 PC 안에 임시 서버를 열어 시험)"""
    import socket

    from vision_inspection.camera_scan import scan_hosts

    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen()
    port = server.getsockname()[1]
    try:
        assert scan_hosts(["127.0.0.1"], port=port) == ["127.0.0.1"]
        closed = socket.socket()
        closed.bind(("127.0.0.1", 0))
        free_port = closed.getsockname()[1]
        closed.close()
        assert scan_hosts(["127.0.0.1"], port=free_port, timeout=0.2) == []
    finally:
        server.close()


def test_dialog_accepts_plain_ip_and_lists_found_ip_camera():
    """찾은 IP 카메라는 목록에 나오고, IP 주소만 입력해도 그대로 저장 값이 된다."""
    d = CameraDialog({"front": "192.168.1.41"}, [("IP 카메라 192.168.1.41", "192.168.1.41")])
    assert d.combos["front"].currentText() == "IP 카메라 192.168.1.41"
    d.combos["back"].setCurrentText("192.168.1.160")  # 직접 입력
    assert d.sources() == {"front": "192.168.1.41", "back": "192.168.1.160"}


def test_save_and_reload_plain_ip(tmp_path):
    """IP 주소만 적은 설정이 저장하고 다시 읽어도 문자열 그대로다."""
    from vision_inspection.config import load_config, save_cameras

    path = tmp_path / "c.yaml"
    path.write_text("cameras:\n  front: 0\npaths:\n  data: d\n", encoding="utf-8")
    save_cameras(path, {"front": "192.168.1.41", "back": 1})
    assert load_config(path)["cameras"] == {"front": "192.168.1.41", "back": 1}
