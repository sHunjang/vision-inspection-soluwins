"""camera/rtsp_source.py 테스트. 실제 카메라 없이, cv2.VideoCapture 와 같은 모양의 가짜 읽기 도구로 확인한다."""

from __future__ import annotations

import logging
import threading
import time

import numpy as np
import pytest

from vision_inspection.camera.base import SourceState
from vision_inspection.camera.factory import build_sources
from vision_inspection.camera.rtsp_source import (
    RtspSource,
    build_rtsp_url,
    open_capture,
)
from vision_inspection.config import CameraConfig

FAST = {"reconnect_min": 0.02, "reconnect_max": 0.08}


def _wait(condition, timeout: float = 3.0) -> bool:
    """조건이 참이 될 때까지 기다린다."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.005)
    return condition()


class FakeCapture:
    """정해 둔 만큼 프레임을 주고 그 뒤로는 읽기에 실패하는 가짜. block 이 있으면 그 이벤트가 켜질 때까지 읽기가 멈춘다."""

    def __init__(self, frames: int = 1000, opened: bool = True, block: threading.Event | None = None, delay: float = 0.002) -> None:
        """frames 는 줄 프레임 수, opened 는 연결 성공 여부."""
        self._left = frames
        self._opened = opened
        self._block = block
        self._delay = delay
        self.count = 0
        self.released = False

    def isOpened(self) -> bool:
        """연결 여부."""
        return self._opened

    def read(self):
        """프레임 1장. 더 줄 것이 없으면 실패."""
        if self._block is not None:
            self._block.wait(5)
        time.sleep(self._delay)
        if self._left <= 0:
            return False, None
        self._left -= 1
        self.count += 1
        return True, np.full((8, 12, 3), self.count % 250, dtype=np.uint8)

    def release(self) -> None:
        """닫힘 표시."""
        self.released = True


class Script:
    """연결할 때마다 미리 정한 가짜를 차례로 내준다. 다 쓰면 마지막 것을 계속 쓴다."""

    def __init__(self, *captures: FakeCapture) -> None:
        """내줄 가짜들."""
        self.captures = list(captures)
        self.urls: list[str] = []

    def __call__(self, url: str) -> FakeCapture:
        """주소를 기록하고 다음 가짜를 돌려준다."""
        self.urls.append(url)
        index = min(len(self.urls) - 1, len(self.captures) - 1)
        return self.captures[index]


def _source(script, **kwargs) -> RtspSource:
    """테스트용 공급원."""
    return RtspSource(2, "rtsp://user:pw@cam:554/s", "rtsp://cam:554/s", capture_factory=script, **{**FAST, **kwargs})


def test_연결되면_프레임을_계속_갱신하고_읽기_전용이다():
    source = _source(Script(FakeCapture()))
    source.start()
    try:
        assert _wait(lambda: source.state is SourceState.CONNECTED)
        first = source.latest_frame()
        assert first is not None and not first.image.flags.writeable
        assert _wait(lambda: source.latest_frame().received_at > first.received_at)
        with pytest.raises(ValueError):
            first.image[0, 0, 0] = 1
    finally:
        source.stop()
    assert source.state is SourceState.STOPPED


def test_시작_전에는_프레임이_없다():
    source = _source(Script(FakeCapture()))
    assert source.latest_frame() is None and source.state is SourceState.STOPPED


def test_읽기가_실패하면_끊김으로_바뀌고_다시_연결한다():
    first = FakeCapture(frames=5)
    second = FakeCapture()
    source = _source(Script(first, second))
    source.start()
    try:
        assert _wait(lambda: second.count > 0)
        assert first.released
        assert source.reconnect_count == 1
        assert _wait(lambda: source.state is SourceState.CONNECTED)
    finally:
        source.stop()


def test_연결에_계속_실패해도_예외_없이_재시도한다():
    script = Script(FakeCapture(opened=False), FakeCapture(opened=False), FakeCapture())
    source = _source(script)
    source.start()
    try:
        assert _wait(lambda: source.state is SourceState.CONNECTED)
        assert len(script.urls) == 3
        assert source.reconnect_count == 0  # 한 번도 연결되지 않았다가 처음 붙은 것은 '재연결'이 아니다
    finally:
        source.stop()


def test_연결_도구를_만들다_예외가_나도_스레드는_살아서_재시도한다():
    calls = []

    def factory(_url):
        """처음 두 번은 예외, 그 뒤로는 정상."""
        calls.append(1)
        if len(calls) <= 2:
            raise RuntimeError("연결 실패")
        return FakeCapture()

    source = RtspSource(1, "rtsp://x", "rtsp://x", capture_factory=factory, **FAST)
    source.start()
    try:
        assert _wait(lambda: source.state is SourceState.CONNECTED)
    finally:
        source.stop()


def test_읽기_중_예외도_끊김으로_처리한다():
    class Exploding(FakeCapture):
        """첫 읽기에서 예외."""

        def read(self):
            """항상 예외."""
            raise RuntimeError("디코더 오류")

    good = FakeCapture()
    source = _source(Script(Exploding(), good))
    source.start()
    try:
        assert _wait(lambda: good.count > 0)
    finally:
        source.stop()


def test_읽기가_멈추면_일정_시간_뒤_끊김으로_보고하고_프레임은_오래된_채_남는다():
    block = threading.Event()
    class StallAfterThree(FakeCapture):
        """3장 준 뒤 읽기가 멈춘다. (네트워크가 끊겨 read 가 돌아오지 않는 상황)"""

        def read(self):
            """3장 뒤에는 block 이 풀릴 때까지 멈춤."""
            if self.count >= 3:
                block.wait(5)
                return False, None
            return super().read()

    cap_blocking = StallAfterThree()
    source = _source(Script(cap_blocking), stale_seconds=0.15)
    source.start()
    try:
        assert _wait(lambda: cap_blocking.count == 3)
        assert _wait(lambda: source.state is SourceState.DISCONNECTED)
        frame = source.latest_frame()
        assert frame is not None and time.monotonic() - frame.received_at > 0.1  # 촬영 담당이 거부할 수 있도록 시각이 그대로다
    finally:
        block.set()
        source.stop()


def test_정지하면_연결을_닫는다():
    cap = FakeCapture()
    source = _source(Script(cap))
    source.start()
    assert _wait(lambda: cap.count > 0)
    source.stop()
    assert cap.released and source.state is SourceState.STOPPED


def test_시작을_두_번_불러도_스레드는_하나():
    script = Script(FakeCapture())
    source = _source(script)
    source.start()
    source.start()
    try:
        assert _wait(lambda: source.state is SourceState.CONNECTED)
        assert len(script.urls) == 1
    finally:
        source.stop()


def test_주소를_만들_때_계정의_특수문자를_인코딩한다():
    url = build_rtsp_url("adm@in", "p:w/d#1", "10.0.0.5", 554, "stream1")
    assert url == "rtsp://adm%40in:p%3Aw%2Fd%231@10.0.0.5:554/stream1"
    assert build_rtsp_url("", "", "h", 8554, "/live") == "rtsp://h:8554/live"


def test_로그와_표시에_비밀번호가_나오지_않는다(caplog):
    caplog.set_level(logging.DEBUG)
    source = _source(Script(FakeCapture(opened=False)))
    source.start()
    time.sleep(0.1)
    source.stop()
    assert "pw" not in caplog.text and "user" not in caplog.text
    assert "pw" not in repr(source)


def _config(mode: str = "rtsp", hosts=("h1", "h2", "h3", "h4", "h5"), password="비밀 번호!") -> CameraConfig:
    """테스트용 카메라 설정."""
    return CameraConfig(
        mode=mode, username="admin", password=password, hosts=tuple(hosts), rtsp_port=554, rtsp_path="/s",
        max_frame_age_ms=500, sample_dir=None,
    )


def test_팩토리는_면_번호와_주소를_맞춰_만든다(caplog):
    caplog.set_level(logging.DEBUG)
    sources = build_sources(_config())
    assert [s.face for s in sources] == [1, 2, 3, 4, 5]
    assert sources[2]._url == "rtsp://admin:%EB%B9%84%EB%B0%80%20%EB%B2%88%ED%98%B8%21@h3:554/s"
    assert sources[2]._name == "rtsp://h3:554/s"
    assert "admin" not in repr(sources[0])


def test_팩토리는_잘못된_설정을_거부한다():
    with pytest.raises(ValueError, match="hosts"):
        build_sources(_config(hosts=("h1",)))
    with pytest.raises(ValueError, match="camera.mode"):
        build_sources(_config(mode="bluetooth"))


def test_실제_OpenCV로_영상_파일을_열어_프레임을_받는다(tmp_path):
    """RTSP 주소 대신 영상 파일 경로를 넘겨도 같은 읽기 방식(FFmpeg)으로 동작하는지 확인한다. (카메라 없이 하는 최대한의 실물 확인)"""
    import cv2

    video = tmp_path / "v.avi"
    writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"MJPG"), 10, (64, 48))
    if not writer.isOpened():
        pytest.skip("이 환경에서는 영상 파일을 만들 수 없습니다")
    for n in range(20):
        writer.write(np.full((48, 64, 3), n * 10, dtype=np.uint8))
    writer.release()
    source = RtspSource(1, str(video), "file", capture_factory=open_capture, **FAST)
    source.start()
    try:
        assert _wait(lambda: source.latest_frame() is not None, 5)
        assert source.latest_frame().image.shape == (48, 64, 3)
    finally:
        source.stop()

