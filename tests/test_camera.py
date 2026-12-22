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


def test_ip_address_only_becomes_rtsp_url():
    """IP 주소만 적으면 RTSP 주소로 바뀌고, 그 밖의 값은 그대로다."""
    from vision_inspection.camera import is_ip_address, rtsp_url

    assert rtsp_url("192.168.1.41") == "rtsp://192.168.1.41:554/stream1"
    assert rtsp_url(" 192.168.1.41 ") == "rtsp://192.168.1.41:554/stream1"
    assert rtsp_url("rtsp://u:p@10.0.0.5:554/x") == "rtsp://u:p@10.0.0.5:554/x"
    assert rtsp_url(0) == 0 and rtsp_url("usb3v:0") == "usb3v:0" and rtsp_url("a.avi") == "a.avi"
    assert is_ip_address("10.0.0.1") and not is_ip_address("10.0.0") and not is_ip_address("300.1.1.1")
    assert not is_ip_address("1.2.3.x")


class _FakeStream:
    """초당 약 100장씩 번호가 붙은 프레임을 내보내는 가짜 카메라. count 장을 내보내면 읽기에 실패한다."""

    def __init__(self, count: int = 10_000) -> None:
        self.n = 0
        self.count = count
        self.released = False

    def isOpened(self):
        return True

    def read(self):
        import time

        time.sleep(0.01)
        self.n += 1
        if self.n > self.count:
            return False, None
        return True, np.full((2, 2, 3), self.n % 256, np.uint8)

    def release(self):
        self.released = True


def test_latest_frame_reader_skips_backlog():
    """천천히 읽어도 오래된 프레임이 쌓이지 않고 최신 프레임을 받는다."""
    import time

    from vision_inspection.camera import LatestFrameReader

    fake = _FakeStream()
    reader = LatestFrameReader(fake)
    time.sleep(0.5)                       # 읽지 않는 동안 카메라는 약 50장을 내보낸다
    ok, frame = reader.read()
    reader.release()
    assert ok
    assert fake.n >= 30                   # 카메라는 계속 달렸고
    assert int(frame[0, 0, 0]) >= 30      # 받은 사진은 첫 장들이 아니라 최신 쪽이다
    assert fake.released


def test_latest_frame_reader_does_not_repeat_same_frame():
    """같은 프레임을 두 번 주지 않고, 새 프레임이 올 때까지 기다린다."""
    from vision_inspection.camera import LatestFrameReader

    reader = LatestFrameReader(_FakeStream())
    first = int(reader.read()[1][0, 0, 0])
    second = int(reader.read()[1][0, 0, 0])
    reader.release()
    assert second > first


def test_latest_frame_reader_reports_failure_when_stream_ends():
    """카메라가 끊겨 읽기에 실패하면 read() 도 실패로 알린다."""
    import time

    from vision_inspection.camera import LatestFrameReader

    reader = LatestFrameReader(_FakeStream(count=3))
    time.sleep(0.2)
    reader.read()                          # 마지막으로 받은 프레임
    ok, _ = reader.read()
    assert not ok and not reader.isOpened()
    reader.release()


def test_industrial_camera_keeps_only_latest_frame(monkeypatch):
    """산업용 카메라도 배경에서 계속 읽어, 느리게 읽어도 오래된 사진이 아니라 최신 사진을 받는다."""
    import time

    from vision_inspection import camera

    class FakeUsb:
        def __init__(self, source):
            self.n = 0

        def isOpened(self):
            return True

        def set(self, prop, value):
            return False

        def read(self):
            time.sleep(0.01)  # 카메라가 새 사진을 내보내는 간격
            self.n += 1
            return True, np.full((2, 2, 3), self.n % 256, np.uint8)

        def release(self):
            pass

    monkeypatch.setattr(camera, "Usb3VisionCapture", FakeUsb)
    cap = open_camera("usb3v:0")
    try:
        assert isinstance(cap, camera.LatestFrameReader)
        cap.read()
        time.sleep(0.3)  # 화면을 그리느라 읽는 쪽이 쉰다 (그동안 약 30장이 찍힌다)
        ok, frame = cap.read()
        assert ok and int(frame[0, 0, 0]) >= 15  # 쌓인 옛 사진(2번째)이 아니라 최근 사진
    finally:
        cap.release()
