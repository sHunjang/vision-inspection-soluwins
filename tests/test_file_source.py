"""camera/file_source.py 테스트: 샘플 공급, 상태, 재연결, 끊김 흉내."""

from __future__ import annotations

import time

import cv2
import numpy as np
import pytest

from vision_inspection.camera.base import SourceState
from vision_inspection.camera.file_source import FileSource
from vision_inspection.camera.sample_media import make_sample_image, write_sample_media

FPS = 100.0  # 테스트가 오래 걸리지 않도록 빠르게


def _wait_until(condition, timeout=5.0):
    """조건이 참이 될 때까지 기다린다. 시간 안에 안 되면 False."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.01)
    return False


@pytest.fixture
def samples(tmp_path):
    """face1~5 샘플 폴더 (면마다 3장)."""
    write_sample_media(tmp_path, count=3, size=(40, 60))
    return tmp_path


@pytest.fixture
def source(samples):
    """face1 샘플 폴더를 읽는 공급원. 테스트가 끝나면 멈춘다."""
    src = FileSource(1, samples / "face1", fps=FPS, reconnect_interval=0.05)
    yield src
    src.stop()


def test_initial_state_stopped_no_frame(source):
    """시작 전에는 멈춤 상태이고 프레임이 없다."""
    assert source.state is SourceState.STOPPED
    assert source.latest_frame() is None


def test_invalid_fps(samples):
    """fps 가 0 이하이면 거부된다."""
    with pytest.raises(ValueError):
        FileSource(1, samples / "face1", fps=0)


def test_produces_connected_frames(source):
    """시작하면 연결됨 상태가 되고 프레임이 들어온다."""
    source.start()
    assert _wait_until(lambda: source.latest_frame() is not None)
    assert source.state is SourceState.CONNECTED
    frame = source.latest_frame()
    assert frame.image.shape == (40, 60, 3)
    assert frame.captured_at.tzinfo is not None


def test_frame_is_read_only(source):
    """받아간 프레임을 실수로 고칠 수 없다. (여러 곳에서 같은 프레임을 보므로)"""
    source.start()
    assert _wait_until(lambda: source.latest_frame() is not None)
    with pytest.raises(ValueError):
        source.latest_frame().image[0, 0, 0] = 1


def test_frames_keep_refreshing(source):
    """프레임이 계속 새로 갱신된다. (받은 시각이 점점 늦어진다)"""
    source.start()
    assert _wait_until(lambda: source.latest_frame() is not None)
    first = source.latest_frame().received_at
    assert _wait_until(lambda: source.latest_frame().received_at > first)


def test_cycles_through_images(source):
    """폴더의 이미지를 돌아가며 보여준다."""
    source.start()
    seen: set[bytes] = set()
    assert _wait_until(lambda: (seen.add(source.latest_frame().image.tobytes()) if source.latest_frame() else None) or len(seen) >= 3)


def test_stop_resets_state_and_thread(source):
    """멈추면 상태가 STOPPED 가 되고, 다시 시작할 수 있다."""
    source.start()
    assert _wait_until(lambda: source.state is SourceState.CONNECTED)
    source.stop()
    assert source.state is SourceState.STOPPED
    source.start()
    assert _wait_until(lambda: source.state is SourceState.CONNECTED)


def test_double_start_keeps_one_thread(source):
    """두 번 시작해도 스레드는 하나다."""
    source.start()
    first = source._thread
    source.start()
    assert source._thread is first


def test_missing_path_disconnected_then_recovers(tmp_path):
    """경로가 없으면 '끊김'이고, 나중에 파일이 생기면 알아서 다시 연결된다. (재연결 동작)"""
    folder = tmp_path / "face1"
    src = FileSource(1, folder, fps=FPS, reconnect_interval=0.05)
    try:
        src.start()
        assert _wait_until(lambda: src.state is SourceState.DISCONNECTED)
        assert src.latest_frame() is None

        write_sample_media(tmp_path, count=1, size=(40, 60))
        assert _wait_until(lambda: src.state is SourceState.CONNECTED)
        assert src.latest_frame() is not None
    finally:
        src.stop()


def test_outage_stops_updates_and_recovers(source):
    """끊김을 흉내내면 프레임 갱신이 멈추고 상태가 DISCONNECTED 가 되며, 해제하면 복구된다."""
    source.start()
    assert _wait_until(lambda: source.state is SourceState.CONNECTED)

    source.simulate_outage(True)
    assert _wait_until(lambda: source.state is SourceState.DISCONNECTED)
    time.sleep(0.1)
    frozen = source.latest_frame().received_at
    time.sleep(0.2)
    assert source.latest_frame().received_at == frozen  # 갱신이 멈춤

    source.simulate_outage(False)
    assert _wait_until(lambda: source.state is SourceState.CONNECTED)
    assert _wait_until(lambda: source.latest_frame().received_at > frozen)


def test_single_image_file(tmp_path):
    """이미지 파일 하나도 공급원이 된다."""
    path = tmp_path / "한글 이미지.png"
    ok, enc = cv2.imencode(".png", make_sample_image(1, 0, size=(30, 50)))
    assert ok
    path.write_bytes(enc.tobytes())
    src = FileSource(1, path, fps=FPS)
    try:
        src.start()
        assert _wait_until(lambda: src.latest_frame() is not None)
        assert src.latest_frame().image.shape == (30, 50, 3)
    finally:
        src.stop()


def test_video_file_loops(tmp_path):
    """영상 파일은 끝나면 처음부터 반복 재생된다."""
    path = tmp_path / "clip.avi"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10.0, (60, 40))
    if not writer.isOpened():
        pytest.skip("이 환경의 OpenCV 에서 MJPG 영상을 만들 수 없어 건너뜁니다")
    for i in range(3):
        writer.write(np.full((40, 60, 3), i * 40, dtype=np.uint8))
    writer.release()

    src = FileSource(1, path, fps=FPS)
    try:
        src.start()
        assert _wait_until(lambda: src.latest_frame() is not None)
        first = src.latest_frame().received_at
        time.sleep(0.15)  # 영상은 3프레임뿐이므로 이 시간이면 여러 번 반복된다
        assert src.latest_frame().received_at > first
        assert src.state is SourceState.CONNECTED
    finally:
        src.stop()


def test_folder_with_no_images_is_disconnected(tmp_path):
    """이미지가 없는 빈 폴더는 연결 끊김으로 처리된다."""
    (tmp_path / "face1").mkdir()
    src = FileSource(1, tmp_path / "face1", fps=FPS, reconnect_interval=0.05)
    try:
        src.start()
        assert _wait_until(lambda: src.state is SourceState.DISCONNECTED)
    finally:
        src.stop()
