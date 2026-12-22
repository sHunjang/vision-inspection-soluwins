"""샘플 영상 파일로 5면 동시 촬영과 고장 대응을 시험한다."""
import threading
import time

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


def test_process_runs_on_each_frame(video):
    """process 로 넘긴 함수는 면마다 찍은 사진에 적용된다. (미리보기에서 사진 줄이기를 병렬로 하려고)"""
    cams = CameraSet({f: video for f in FACES})
    frames, errors = cams.capture(flush=1, process=lambda img: img[::2, ::2])
    cams.close()
    assert not errors and all(img.shape[:2] == (24, 32) for img in frames.values())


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


def test_constructor_does_not_open_cameras(monkeypatch):
    """CameraSet 을 만들 때는 카메라를 열지 않는다. (닿지 않는 카메라 때문에 시작이 멈추지 않게)"""
    from vision_inspection import multi_camera as mc

    calls = []
    monkeypatch.setattr(mc, "open_camera", lambda source: calls.append(source))
    mc.CameraSet({"front": 9, "back": "rtsp://192.0.2.1/x"})
    assert calls == []


def test_backoff_skips_reopening_failed_camera(monkeypatch):
    """미리보기(backoff=True)는 연결을 배경에서 하고, 실패한 카메라를 매번 다시 열지 않는다.
    검사 촬영은 항상 시도한다."""
    from vision_inspection import multi_camera as mc

    calls = []

    def fake_open(source):
        calls.append(source)
        raise mc.CameraError("실패")

    monkeypatch.setattr(mc, "open_camera", fake_open)
    cams = mc.CameraSet({"front": 9})
    cams.capture(flush=1, backoff=True)       # 첫 미리보기: 배경에서 연결을 시도한다
    cams._connecting["front"].join()
    assert len(calls) == 1
    cams.capture(flush=1, backoff=True)
    cams.capture(flush=1, backoff=True)
    assert len(calls) == 1                    # 대기 중이라 더 열지 않음
    cams.capture(flush=5)                     # 검사 촬영은 바로 시도
    assert len(calls) == 2


def test_preview_does_not_wait_for_slow_camera(monkeypatch, video):
    """연결이 느린 카메라가 있어도 미리보기는 기다리지 않고, 다른 카메라는 바로 보여 준다."""
    import threading
    import time

    from vision_inspection import multi_camera as mc

    release = threading.Event()
    real_open = mc.open_camera

    def slow_open(source):
        if source == "slow":
            release.wait(5)
            raise mc.CameraError("늦게 실패")
        return real_open(source)

    monkeypatch.setattr(mc, "open_camera", slow_open)
    cams = mc.CameraSet({"front": video, "back": "slow"})
    cams.capture(flush=1, backoff=True)       # front 연결 시작
    cams._connecting["front"].join()
    t0 = time.perf_counter()
    frames, errors = cams.capture(flush=1, backoff=True)
    assert time.perf_counter() - t0 < 2       # slow 카메라를 기다리지 않는다
    assert "front" in frames and errors["back"] == "연결 중..."
    release.set()
    cams.close()


def test_inspection_capture_waits_for_camera_being_connected(monkeypatch, video):
    """연결 중인 카메라는 검사 촬영이 끝나기를 기다렸다 쓴다. (같은 카메라를 두 번 열지 않는다)"""
    import time

    from vision_inspection import multi_camera as mc

    opened = []
    real_open = mc.open_camera

    def counting_open(source):
        opened.append(source)
        time.sleep(0.3)
        return real_open(source)

    monkeypatch.setattr(mc, "open_camera", counting_open)
    cams = mc.CameraSet({"front": video})
    cams.capture(flush=1, backoff=True)       # 배경 연결 시작
    frames, errors = cams.capture(flush=5)    # 검사 촬영: 연결이 끝나기를 기다림
    cams.close()
    assert "front" in frames and not errors
    assert len(opened) == 1


def test_connection_opened_after_close_is_dropped(monkeypatch, video):
    """연결하는 동안 close() 가 불리면, 늦게 열린 카메라는 버린다."""
    import threading

    from vision_inspection import multi_camera as mc

    gate = threading.Event()
    real_open = mc.open_camera

    def gated_open(source):
        gate.wait(3)
        return real_open(source)

    monkeypatch.setattr(mc, "open_camera", gated_open)
    cams = mc.CameraSet({"front": video})
    cams.capture(flush=1, backoff=True)
    cams.close()
    gate.set()
    cams._connecting["front"].join()
    assert "front" not in cams.caps


def test_capture_face_reads_only_that_face(video):
    """미리보기용: 한 면만 따로 찍는다. 설정에 없는 면은 '카메라 없음'."""
    cams = CameraSet({"front": video})
    for _ in range(50):  # 배경에서 연결될 때까지
        frame, _ = cams.capture_face("front")
        if frame is not None:
            break
        time.sleep(0.05)
    assert frame is not None and frame.shape[:2] == (48, 64)
    assert cams.capture_face("back") == (None, "카메라 없음")
    cams.close()


def test_close_waits_for_face_being_read(video):
    """한 면을 읽는 중에 닫아도 읽던 카메라를 먼저 끝내고 닫는다 (읽는 도중 해제로 죽지 않게)."""
    cams = CameraSet({"front": video})
    for _ in range(50):
        if cams.capture_face("front")[0] is not None:
            break
        time.sleep(0.05)
    done = []
    with cams._face_lock("front"):  # 읽는 중이라고 본다
        t = threading.Thread(target=lambda: (cams.close(), done.append(1)))
        t.start()
        time.sleep(0.2)
        assert not done  # 읽기가 끝날 때까지 닫지 않는다
    t.join(timeout=3)
    assert done and not cams.caps
