"""camera/usb_source.py 테스트. 재연결과 최신 프레임 동작은 RtspSource 와 같으므로(test_rtsp_source.py), 여기서는 USB 에 고유한 부분만 확인한다."""

from __future__ import annotations

import time

from test_rtsp_source import FakeCapture, _wait

from vision_inspection.camera.base import SourceState
from vision_inspection.camera.factory import build_sources
from vision_inspection.camera.usb_source import UsbSource, open_usb_capture
from vision_inspection.config import CameraConfig

FAST = {"reconnect_min": 0.02, "reconnect_max": 0.08}


def test_장치_번호와_영상_설정으로_연결한다():
    calls = []

    def factory(index, width, height, fps):
        """받은 인자를 기록한다."""
        calls.append((index, width, height, fps))
        return FakeCapture()

    source = UsbSource(3, 2, 1280, 720, 30, capture_factory=factory, **FAST)
    source.start()
    try:
        assert _wait(lambda: source.state is SourceState.CONNECTED)
        assert calls == [(2, 1280, 720, 30)]
        frame = source.latest_frame()
        assert frame is not None and not frame.image.flags.writeable
    finally:
        source.stop()
    assert source.state is SourceState.STOPPED


def test_뽑았다_다시_꽂으면_재연결한다():
    """읽기가 실패하면(케이블 뽑힘) 끊김이 되고, 다시 열리면(다시 꽂음) 복구되며 재연결 횟수가 늘어난다."""
    captures = [FakeCapture(frames=4), FakeCapture(opened=False), FakeCapture()]
    index = {"n": 0}

    def factory(_i, _w, _h, _f):
        """차례대로: 정상 -> 뽑힘(열기 실패) -> 다시 정상."""
        cap = captures[min(index["n"], len(captures) - 1)]
        index["n"] += 1
        return cap

    source = UsbSource(1, 0, capture_factory=factory, **FAST)
    source.start()
    try:
        assert _wait(lambda: captures[2].count > 0)
        assert source.reconnect_count == 1
        assert _wait(lambda: source.state is SourceState.CONNECTED)
    finally:
        source.stop()


def test_안전한_표시_이름과_스레드_이름():
    source = UsbSource(4, 1, capture_factory=lambda *_: FakeCapture(), **FAST)
    assert repr(source) == "UsbSource(face=4, USB 장치 1)"
    source.start()
    try:
        assert source._thread is not None and source._thread.name == "usb-source-4"
    finally:
        source.stop()


def test_없는_장치는_열리지_않고_예외도_없다():
    capture = open_usb_capture(99)
    try:
        assert not capture.isOpened()
    finally:
        capture.release()


def _config(devices=(0, 1, 2, 3, 4)) -> CameraConfig:
    """USB 모드 카메라 설정."""
    return CameraConfig(
        mode="usb", username="", password="", hosts=(), rtsp_port=0, rtsp_path="", max_frame_age_ms=500,
        sample_dir=None, usb_devices=tuple(devices), usb_width=640, usb_height=480, usb_fps=15,
    )


def test_팩토리는_장치_번호를_면_순서대로_연결한다():
    sources = build_sources(_config((4, 3, 2, 1, 0)))
    assert [s.face for s in sources] == [1, 2, 3, 4, 5]
    assert all(isinstance(s, UsbSource) for s in sources)
    assert [s._name for s in sources] == [f"USB 장치 {i}" for i in (4, 3, 2, 1, 0)]
    assert all(s.state is SourceState.STOPPED for s in sources)


def test_연결되지_않은_USB_카메라도_앱은_시작되고_끊김으로_보인다():
    """장치가 없어도 start() 는 바로 돌아오고, 상태가 끊김으로 표시된다. (검사 화면은 그 면만 막는다)"""
    sources = build_sources(_config((90, 91, 92, 93, 94)))
    for s in sources:
        s.start()
    try:
        assert _wait(lambda: all(s.state is SourceState.DISCONNECTED for s in sources), 8)
    finally:
        for s in sources:
            s.stop()
    time.sleep(0)
