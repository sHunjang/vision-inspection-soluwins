"""config.py 테스트: 정상 설정, 누락, 잘못된 값, 예시 값 그대로, 비밀번호 가리기."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
import yaml

from vision_inspection.config import ConfigError, load_config, parse_config

EXAMPLE = Path(__file__).resolve().parents[1] / "configs" / "config.example.yaml"


def _valid() -> dict:
    """실제 값처럼 채운 정상 설정 딕셔너리 (예시 파일을 바탕으로 가짜 값을 실제처럼 바꾼다)."""
    raw = copy.deepcopy(yaml.safe_load(EXAMPLE.read_text(encoding="utf-8")))
    raw["camera"].update(username="admin", password="secret-cam", hosts=[f"10.0.0.{i}" for i in range(1, 6)])
    raw["database"].update(host="10.0.1.1", password="secret-db")
    return raw


def test_example_file_is_valid_in_file_mode():
    """예시 파일은 file 모드로 바꾸면 그대로 읽힌다. (예시 파일의 항목이 코드와 어긋나지 않는지 확인)"""
    raw = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))
    raw["camera"]["mode"] = "file"
    raw["database"].update(host="10.0.1.1", password="x")
    cfg = parse_config(raw)
    assert cfg.camera.mode == "file"
    assert len(cfg.camera.hosts) == 5


def test_example_file_rejected_in_rtsp_mode():
    """예시 파일을 그대로 쓰면(빈칸 표시가 남아 있으면) 거부된다."""
    raw = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))
    with pytest.raises(ConfigError, match="예시 값 그대로"):
        parse_config(raw)


def test_valid_config_parsed():
    """정상 설정은 타입이 맞는 객체로 변환된다."""
    cfg = parse_config(_valid())
    assert cfg.database.port == 5432
    assert cfg.storage.image_root == Path("D:/vision-data/images")
    assert cfg.retry.max_seconds == 60.0
    assert cfg.inspection.allow_missing_faces is False
    assert cfg.logging.level == "INFO"


def test_passwords_hidden_in_repr():
    """설정 객체를 출력해도 비밀번호와 카메라 계정이 보이지 않는다."""
    text = repr(parse_config(_valid()))
    assert "secret-db" not in text
    assert "secret-cam" not in text
    assert "admin" not in text


def test_missing_file(tmp_path):
    """파일이 없으면 만드는 방법을 안내한다."""
    with pytest.raises(ConfigError, match="설정 파일이 없습니다"):
        load_config(tmp_path / "nope.yaml")


def test_broken_yaml(tmp_path):
    """yaml 문법 오류는 ConfigError 로 알린다."""
    path = tmp_path / "bad.yaml"
    path.write_text("camera: [unclosed", encoding="utf-8")
    with pytest.raises(ConfigError, match="yaml"):
        load_config(path)


def test_load_config_roundtrip(tmp_path):
    """파일로 저장했다가 읽어도 같은 결과가 나온다."""
    path = tmp_path / "config.local.yaml"
    path.write_text(yaml.safe_dump(_valid(), allow_unicode=True), encoding="utf-8")
    assert load_config(path).database.host == "10.0.1.1"


@pytest.mark.parametrize("section,key", [("database", "host"), ("storage", "image_root"), ("retry", "min_seconds")])
def test_missing_key(section, key):
    """필수 항목이 빠지면 어떤 항목인지 알려준다."""
    raw = _valid()
    del raw[section][key]
    with pytest.raises(ConfigError, match=f"{section}.{key}"):
        parse_config(raw)


def test_missing_section():
    """섹션 전체가 없으면 거부된다."""
    raw = _valid()
    del raw["alert"]
    with pytest.raises(ConfigError, match="alert"):
        parse_config(raw)


@pytest.mark.parametrize(
    "mutate,message",
    [
        (lambda r: r["database"].update(port="5432"), "database.port"),
        (lambda r: r["database"].update(port=70000), "1~65535"),
        (lambda r: r["database"].update(sslmode="maybe"), "sslmode"),
        (lambda r: r["camera"].update(hosts=["a", "b"]), "camera.hosts"),
        (lambda r: r["camera"].update(mode="bluetooth"), "camera.mode"),
        (lambda r: r["camera"].update(max_frame_age_ms=0), "max_frame_age_ms"),
        (lambda r: r["retry"].update(min_seconds=10, max_seconds=5), "retry.max_seconds"),
        (lambda r: r["inspection"].update(allow_missing_faces="yes"), "allow_missing_faces"),
        (lambda r: r["alert"].update(disk_free_warn_gb=-1), "disk_free_warn_gb"),
        (lambda r: r["logging"].update(level="LOUD"), "logging.level"),
    ],
)
def test_invalid_values(mutate, message):
    """잘못된 값은 어느 항목이 문제인지 메시지에 포함해서 거부된다."""
    raw = _valid()
    mutate(raw)
    with pytest.raises(ConfigError, match=message):
        parse_config(raw)


def test_file_mode_requires_sample_dir():
    """file 모드인데 샘플 폴더가 없으면 거부된다."""
    raw = _valid()
    raw["camera"].update(mode="file", sample_dir=None)
    with pytest.raises(ConfigError, match="sample_dir"):
        parse_config(raw)


def test_usb_optional():
    """usb 항목이 비어 있어도 읽힌다. (USB 기능을 쓰지 않음)"""
    raw = _valid()
    raw["usb"] = {"path": None}
    assert parse_config(raw).usb.path is None
    del raw["usb"]
    assert parse_config(raw).usb.path is None


def _usb_raw() -> dict:
    """USB 모드 설정. (주소, 계정은 없어도 된다)"""
    raw = _valid()
    for key in ("username", "password", "hosts", "rtsp_port", "rtsp_path"):
        raw["camera"].pop(key)
    raw["camera"].update(mode="usb", usb_devices=[2, 0, 1, 3, 4], usb_width=1280, usb_height=720, usb_fps=30)
    return raw


def test_usb_mode_reads_devices_and_video_settings():
    """usb 모드는 주소와 계정 없이 장치 번호 5개와 영상 설정을 읽는다."""
    cam = parse_config(_usb_raw()).camera
    assert cam.mode == "usb" and cam.usb_devices == (2, 0, 1, 3, 4)
    assert (cam.usb_width, cam.usb_height, cam.usb_fps) == (1280, 720, 30)
    assert cam.hosts == ()


def test_usb_mode_defaults_to_camera_defaults():
    """영상 설정을 적지 않으면 0(카메라 기본값)이다."""
    raw = _usb_raw()
    for key in ("usb_width", "usb_height", "usb_fps"):
        raw["camera"].pop(key)
    cam = parse_config(raw).camera
    assert (cam.usb_width, cam.usb_height, cam.usb_fps) == (0, 0, 0)


@pytest.mark.parametrize(
    "change,message",
    [
        (lambda c: c.pop("usb_devices"), "usb_devices"),
        (lambda c: c.update(usb_devices=[0, 1, 2, 3]), "usb_devices"),
        (lambda c: c.update(usb_devices=[0, 1, 2, 3, 3]), "usb_devices"),
        (lambda c: c.update(usb_devices=[0, 1, 2, 3, -1]), "usb_devices"),
        (lambda c: c.update(usb_devices=[0, 1, 2, 3, "4"]), "usb_devices"),
        (lambda c: c.update(usb_devices=[0, 1, 2, 3, True]), "usb_devices"),
        (lambda c: c.update(usb_width=0), "함께"),
        (lambda c: c.update(usb_fps=-5), "usb_fps"),
        (lambda c: c.update(usb_width="넓게"), "usb_width"),
    ],
)
def test_usb_mode_rejects_bad_values(change, message):
    """장치 번호가 5개가 아니거나 겹치거나 음수이면, 영상 설정이 잘못되면 거부한다."""
    raw = _usb_raw()
    change(raw["camera"])
    with pytest.raises(ConfigError, match=message):
        parse_config(raw)


def test_ai_section_is_optional():
    """ai 섹션이 없거나 model_dir 이 비어 있으면 AI 를 쓰지 않는다."""
    raw = _valid()
    raw.pop("ai", None)
    assert parse_config(raw).ai.model_dir is None
    raw["ai"] = {"model_dir": ""}
    assert parse_config(raw).ai.model_dir is None


def test_ai_section_reads_model_dir_and_threads():
    """model_dir 과 threads 를 읽는다."""
    raw = _valid()
    raw["ai"] = {"model_dir": "D:/vision-models/v1", "threads": 4}
    ai = parse_config(raw).ai
    assert ai.model_dir == Path("D:/vision-models/v1") and ai.threads == 4


@pytest.mark.parametrize("ai", [5, {"model_dir": 5}, {"model_dir": "x", "threads": -1}, {"model_dir": "x", "threads": "많이"}, {"threads": True}])
def test_ai_section_rejects_bad_values(ai):
    """형식이 잘못된 ai 설정은 거부한다."""
    raw = _valid()
    raw["ai"] = ai
    with pytest.raises(ConfigError, match="ai"):
        parse_config(raw)
