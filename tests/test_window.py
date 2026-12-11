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
from vision_inspection.quality import QualityLimits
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
    window = MainWindow(cams, tmp_path / "data", ["제품A"], ["납땜 이상"], preview=False)
    window.product.setCurrentText("제품A")
    yield app, window
    cams.close()


def test_capture_then_judge_writes_record(win, tmp_path):
    _app, w = win
    w._t0 = 0.0
    frames, errors = w.cams.capture()
    w.on_captured(frames, errors, str(tmp_path / "data" / "t1"))
    assert w.ok_btn.isEnabled()
    w.judge_result("OK")
    rec = json.loads((tmp_path / "data" / "t1" / "result.json").read_text(encoding="utf-8"))
    assert rec["product"] == "제품A" and rec["human_result"] == "OK"


def test_ng_without_defect_type_is_refused(win, tmp_path):
    _, w = win
    w._t0 = 0.0
    w.on_captured({}, {}, str(tmp_path / "data" / "t2"))
    w.judge_result("NG")
    assert not (tmp_path / "data" / "t2" / "result.json").exists()


def test_ai_result_is_recorded_and_disagreement_noted(win, tmp_path):
    from vision_inspection.judge import FaceResult

    _, w = win
    w._t0 = 0.0
    ai = {"front": FaceResult(120.0, "OK", 0.01), "top": FaceResult(300.0, "NG", 0.01)}
    w.on_captured({}, {}, str(tmp_path / "data" / "t3"), ai)
    assert "AI 판정 NG" in w.status.text()
    w.judge_result("OK")  # 사람이 AI 와 다르게 판정
    rec = json.loads((tmp_path / "data" / "t3" / "result.json").read_text(encoding="utf-8"))
    assert rec["ai_result"] == "NG" and rec["human_result"] == "OK"
    assert rec["ai_scores"] == {"front": 120.0, "top": 300.0}
    assert "다르게 기록" in w.status.text()


def test_worker_runs_judge_after_capture(win, tmp_path):
    from vision_inspection.judge import FaceResult
    from vision_inspection.workers import CaptureWorker

    class FakeJudge:
        def judge(self, product, frames):
            return {f: FaceResult(1.0, "OK", 0.0) for f in frames}

    _, w = win
    got = []
    # 시험 영상은 단색이라 기본 품질 기준에서는 걸러지므로, 기준을 풀어서 AI 호출만 확인한다
    worker = CaptureWorker(w.cams, tmp_path / "data", "제품A", FakeJudge(),
                           QualityLimits(dark=0, bright=256, blur=0))
    worker.done.connect(lambda fr, er, folder, ai, issues: got.append(ai))
    worker.run()
    assert sorted(got[0]) == sorted(FACES)


def test_bad_quality_faces_are_not_sent_to_ai(win, tmp_path):
    from vision_inspection.workers import CaptureWorker

    seen = []

    class SpyJudge:
        def judge(self, product, frames):
            seen.append(sorted(frames))
            return {}

    _, w = win
    got = []
    worker = CaptureWorker(w.cams, tmp_path / "data", "제품A", SpyJudge())   # 기본 기준
    worker.done.connect(lambda fr, er, folder, ai, issues: got.append(issues))
    worker.run()
    assert seen == [[]]                       # 단색 영상 = 초점 흐림 -> AI 에 넘어가지 않음
    assert sorted(got[0]) == sorted(FACES)


def test_quality_issue_shown_and_recorded(win, tmp_path):
    _, w = win
    w._t0 = 0.0
    w.on_captured({}, {}, str(tmp_path / "data" / "t5"), {}, {"top": "너무 어두움"})
    assert "품질 확인 필요" in w.banner.text() and "위(너무 어두움)" in w.banner.text()
    w.judge_result("OK")
    rec = json.loads((tmp_path / "data" / "t5" / "result.json").read_text(encoding="utf-8"))
    assert rec["quality_issues"] == {"top": "너무 어두움"}

def test_heatmap_toggle_changes_ng_face_only(win, tmp_path):
    import numpy as np

    from vision_inspection.judge import FaceResult

    _, w = win
    w._t0 = 0.0
    frame = np.full((120, 160, 3), 100, np.uint8)
    amap = np.zeros((256, 256), np.float32)
    amap[100:160, 100:160] = 300.0
    ai = {"front": FaceResult(300.0, "NG", 0.0, 100.0, amap),
          "back": FaceResult(10.0, "OK", 0.0, 100.0, amap)}
    w.on_captured({"front": frame, "back": frame}, {}, str(tmp_path / "data" / "t4"), ai)
    on = w._frame_to_show("front")
    assert not np.array_equal(on, frame)               # NG 면은 히트맵이 겹침
    assert np.array_equal(w._frame_to_show("back"), frame)  # OK 면은 그대로
    w.heat_toggle.setChecked(False)
    assert np.array_equal(w._frame_to_show("front"), frame)  # 끄면 원래 사진


def test_help_tab_exists(tmp_path):
    from vision_inspection.help_tab import HelpTab

    help_tab = HelpTab()
    assert "검사 시작" in help_tab.view.toPlainText()


def test_choosing_product_preloads_its_models(win):
    """목록에서 제품을 고르면 그 제품의 5면 모델 미리 읽기가 시작된다."""
    import threading

    _app, w = win
    called = threading.Event()
    seen = {}

    class SpyJudge:
        models_dir = None

        def preload(self, product, faces):
            seen["args"] = (product, faces)
            called.set()

    w.judge = SpyJudge()
    w.product.setCurrentIndex(-1)
    w.product.setCurrentIndex(0)
    assert called.wait(3)
    assert seen["args"] == ("제품A", FACES)
