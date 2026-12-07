"""화면을 실제로 띄우지 않고(offscreen) 버튼 흐름만 시험한다."""
import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import cv2
import numpy as np
import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication

from vision_inspection.multi_camera import FACES, CameraSet
from vision_inspection.window import MainWindow


@pytest.fixture
def win(tmp_path):
    app = QApplication.instance() or QApplication([])
    video = tmp_path / "s.avi"
    w = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"MJPG"), 10, (64, 48))
    for i in range(10):
        w.write(np.full((48, 64, 3), i * 20, np.uint8))
    w.release()
    cams = CameraSet({f: str(video) for f in FACES})
    window = MainWindow(cams, tmp_path / "data", ["제품A"], ["납땜 이상"])
    yield app, window
    cams.close()


def test_capture_then_judge_writes_record(win, tmp_path):
    _app, w = win
    w._t0 = 0.0
    frames, errors = w.cams.capture()
    w.on_captured(frames, errors, str(tmp_path / "data" / "t1"))
    assert w.ok_btn.isEnabled()
    w.judge("OK")
    rec = json.loads((tmp_path / "data" / "t1" / "result.json").read_text(encoding="utf-8"))
    assert rec["product"] == "제품A" and rec["human_result"] == "OK"


def test_ng_without_defect_type_is_refused(win, tmp_path):
    _, w = win
    w._t0 = 0.0
    w.on_captured({}, {}, str(tmp_path / "data" / "t2"))
    w.judge("NG")
    assert not (tmp_path / "data" / "t2" / "result.json").exists()
