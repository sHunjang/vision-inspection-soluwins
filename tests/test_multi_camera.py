"""샘플 영상 파일로 5면 동시 촬영과 고장 대응을 시험한다."""
import cv2
import numpy as np
import pytest

from vision_inspection.multi_camera import FACES, CameraSet, save_set


@pytest.fixture
def video(tmp_path):
    path = tmp_path / "s.avi"
    w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10, (64, 48))
    for i in range(10):
        w.write(np.full((48, 64, 3), i * 20, np.uint8))
    w.release()
    return str(path)


def test_all_faces_captured(video):
    cams = CameraSet({f: video for f in FACES})
    frames, errors = cams.capture()
    cams.close()
    assert sorted(frames) == sorted(FACES) and not errors


def test_one_broken_camera_does_not_stop_others(video, tmp_path):
    sources = {f: video for f in FACES}
    sources["back"] = str(tmp_path / "none.avi")
    cams = CameraSet(sources)
    frames, errors = cams.capture()
    cams.close()
    assert "back" in errors and len(frames) == 4


def test_save_set_makes_one_file_per_face(video, tmp_path):
    cams = CameraSet({f: video for f in FACES})
    frames, _ = cams.capture()
    cams.close()
    paths = save_set(frames, tmp_path / "out", "t1")
    assert sorted(p.name for p in paths) == sorted(f"{f}.jpg" for f in FACES)
