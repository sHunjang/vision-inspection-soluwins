"""카메라 없이 샘플 영상 파일로 촬영/저장을 시험한다."""
import cv2
import numpy as np
import pytest

from vision_inspection.camera import CameraError, grab_latest, open_camera, save_frame


@pytest.fixture
def sample_video(tmp_path):
    """검은 화면에 프레임 번호가 밝기인 10프레임짜리 영상을 만든다."""
    path = tmp_path / "s.avi"
    w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10, (64, 48))
    for i in range(10):
        w.write(np.full((48, 64, 3), i * 20, np.uint8))
    w.release()
    return path


def test_grab_latest_returns_newer_frame(sample_video):
    cap = open_camera(str(sample_video))
    first = grab_latest(cap, flush=1)
    later = grab_latest(cap, flush=5)
    cap.release()
    assert later.mean() > first.mean()


def test_open_missing_source_raises(tmp_path):
    with pytest.raises(CameraError):
        open_camera(str(tmp_path / "none.avi"))


def test_save_frame_korean_folder(tmp_path):
    frame = np.zeros((10, 10, 3), np.uint8)
    path = save_frame(frame, tmp_path / "한글폴더")
    assert path.exists() and path.stat().st_size > 0


def test_video_file_loops_at_end(sample_video):
    cap = open_camera(str(sample_video))
    for _ in range(5):  # 영상은 10프레임뿐이라 여러 번 읽으면 끝을 넘는다
        assert grab_latest(cap, flush=5) is not None
    cap.release()


def test_unreachable_rtsp_gives_up_quickly():
    """닿지 않는 IP 카메라는 30초씩 기다리지 않고 몇 초 안에 포기한다. (192.0.2.x 는 시험용으로 비워 둔 주소)"""
    import time

    from vision_inspection.camera import CameraError, open_camera

    t0 = time.perf_counter()
    try:
        open_camera("rtsp://192.0.2.1:554/x")
    except CameraError:
        pass
    else:
        raise AssertionError("열리면 안 된다")
    assert time.perf_counter() - t0 < 10
