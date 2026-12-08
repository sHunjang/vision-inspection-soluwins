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
