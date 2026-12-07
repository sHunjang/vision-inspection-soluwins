"""IP 카메라, USB 카메라, 샘플 영상을 면마다 섞어 쓰는 설정(camera.mode: mixed) 테스트."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
import yaml
from test_integration import _build, qapp  # noqa: F401  (qapp 은 pytest 고정물)

from vision_inspection import app as app_mod
from vision_inspection.camera.factory import build_sources
from vision_inspection.camera.file_source import FileSource
from vision_inspection.camera.rtsp_source import RtspSource
from vision_inspection.camera.usb_source import UsbSource
from vision_inspection.config import ConfigError, parse_config

EXAMPLE = Path(__file__).resolve().parents[1] / "configs" / "config.example.yaml"


def _raw(faces: list, **camera) -> dict:
    """mixed 모드 설정 딕셔너리. (예시 파일을 바탕으로 가짜 값을 실제처럼 채운다)"""
    raw = copy.deepcopy(yaml.safe_load(EXAMPLE.read_text(encoding="utf-8")))
    raw["camera"] = {"mode": "mixed", "max_frame_age_ms": 500, "faces": faces, **camera}
    raw["database"].update(host="10.0.1.1", password="secret-db")
    return raw


IP = {"type": "rtsp", "host": "10.0.0.5"}
MIXED = [IP, {"type": "usb", "device": 0}, {"type": "usb", "device": 1}, {**IP, "host": "10.0.0.6"}, {"type": "usb", "device": 2}]
SHARED = {"username": "admin", "password": "비밀 번호!", "rtsp_path": "/stream1"}


def test_면마다_IP와_USB를_섞어_읽는다():
    camera = parse_config(_raw(MIXED, **SHARED)).camera
    assert camera.mode == "mixed"
    assert [f.type for f in camera.faces] == ["rtsp", "usb", "usb", "rtsp", "usb"]
    assert (camera.faces[0].host, camera.faces[0].port, camera.faces[0].path) == ("10.0.0.5", 554, "/stream1")
    assert camera.faces[1].device == 0 and camera.sample_faces == ()


def test_IP_카메라는_공통_계정을_쓰고_면마다_바꿀_수_있다():
    faces = [{**IP, "username": "other", "password": "pw2", "port": 8554, "path": "/live"}, *MIXED[1:]]
    camera = parse_config(_raw(faces, **SHARED)).camera
    assert (camera.faces[0].username, camera.faces[0].port, camera.faces[0].path) == ("other", 8554, "/live")
    assert (camera.faces[3].username, camera.faces[3].password) == ("admin", "비밀 번호!")


def test_비밀번호는_설정_출력에_나오지_않는다():
    camera = parse_config(_raw(MIXED, **SHARED)).camera
    assert "admin" not in repr(camera) and "비밀" not in repr(camera)


@pytest.mark.parametrize(
    ("faces", "message"),
    [
        (MIXED[:4], "5개"),
        ([{"type": "bluetooth"}, *MIXED[1:]], "type"),
        ([{"type": "usb"}, *MIXED[1:]], "device"),
        ([{"type": "usb", "device": -1}, *MIXED[1:]], "device"),
        ([{"type": "rtsp"}, *MIXED[1:]], "host"),
        ([{"type": "file"}, *MIXED[1:]], "path"),
        ([{"type": "usb", "device": 0}, {"type": "usb", "device": 0}, *MIXED[2:]], "겹칩니다"),
        ([{"type": "rtsp", "host": "cam1.example.invalid"}, *MIXED[1:]], "예시 값"),
        ([{**IP, "port": 70000}, *MIXED[1:]], "port"),
        (["rtsp"] + MIXED[1:], r"faces\[1\]"),
    ],
)
def test_잘못된_면_설정은_이유와_함께_거부한다(faces, message):
    with pytest.raises(ConfigError, match=message):
        parse_config(_raw(faces, **SHARED))


def test_RTSP_경로가_어디에도_없으면_거부한다():
    with pytest.raises(ConfigError, match="rtsp_path"):
        parse_config(_raw(MIXED, username="a", password="b"))


def test_팩토리는_면마다_알맞은_공급원을_만든다(tmp_path):
    faces = [IP, {"type": "usb", "device": 3}, {"type": "file", "path": str(tmp_path / "x.jpg")}, *MIXED[3:]]
    sources = build_sources(parse_config(_raw(faces, **SHARED, usb_width=640, usb_height=480, usb_fps=15)).camera)
    assert [type(s) for s in sources] == [RtspSource, UsbSource, FileSource, RtspSource, UsbSource]
    assert [s.face for s in sources] == [1, 2, 3, 4, 5]
    assert "admin" not in repr(sources[0]) and "10.0.0.5" in repr(sources[0])


def test_샘플_영상을_쓰는_면을_알려준다(tmp_path):
    faces = [IP, {"type": "file", "path": str(tmp_path)}, *MIXED[2:4], {"type": "file", "path": str(tmp_path)}]
    assert parse_config(_raw(faces, **SHARED)).camera.sample_faces == (2, 5)


def test_경고_문구는_샘플을_쓸_때만_만든다():
    assert app_mod._sample_banner(()) is None
    assert "모든 면" in app_mod._sample_banner((1, 2, 3, 4, 5))
    banner = app_mod._sample_banner((2, 5))
    assert "면 2, 5" in banner and "실제 카메라가 아닙니다" in banner


def test_샘플_모드_창에는_경고_줄과_제목_표시가_있다(qapp, tmp_path):  # noqa: F811
    window, shutdown, config = _build(tmp_path, {"host": "127.0.0.1", "port": 1, "dbname": "vision"}, None)
    try:
        assert config.camera.sample_faces == (1, 2, 3, 4, 5)
        assert window.banner.isVisible() and "샘플 영상 사용 중" in window.banner.text()
        assert "샘플 영상 사용 중" in window.windowTitle()
    finally:
        shutdown()
        window.close()
