"""산업용 카메라 부분 테스트: 실제 카메라 없이 변환과 오류 처리만 본다."""
import numpy as np
import pytest

from vision_inspection import industrial_camera as ic
from vision_inspection.camera import CameraError, open_camera


def test_is_industrial():
    assert ic.is_industrial("usb3v:0") and ic.is_industrial("usb3v:12345")
    assert not ic.is_industrial(0) and not ic.is_industrial("rtsp://x")


def test_convert_bgr_and_rgb():
    raw = np.array([10, 20, 30] * 4, np.uint8)  # 2x2 한 가지 색
    assert ic.convert_to_bgr(raw, "BGR8", 2, 2)[0, 0].tolist() == [10, 20, 30]
    assert ic.convert_to_bgr(raw, "RGB8", 2, 2)[0, 0].tolist() == [30, 20, 10]


def test_convert_mono_and_bayer_shapes():
    raw = np.full(16, 100, np.uint8)
    assert ic.convert_to_bgr(raw, "Mono8", 4, 4).shape == (4, 4, 3)
    assert ic.convert_to_bgr(raw, "BayerRG8", 4, 4).shape == (4, 4, 3)
    with pytest.raises(ValueError):
        ic.convert_to_bgr(raw, "Mono12p", 4, 4)


def test_open_fails_cleanly_without_camera(monkeypatch):
    def boom():
        raise RuntimeError("SDK 없음")
    monkeypatch.setattr(ic, "_get_harvester", boom)
    with pytest.raises(CameraError):
        open_camera("usb3v:0")
