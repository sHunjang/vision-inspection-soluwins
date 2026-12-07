"""설정 파일(yaml)을 읽고 검사해서, 타입이 있는 설정 객체로 돌려준다.

원칙: 잘못된 설정은 프로그램 시작 때 한국어 메시지로 알리고 멈춘다.
      (현장에서 반쯤 켜진 상태로 도는 것보다 낫다.)
비밀번호는 repr()과 로그에 찍히지 않도록 가린다.
설계 근거: docs/design/modules.md 6장
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from vision_inspection.domain.models import NUM_FACES

logger = logging.getLogger(__name__)

PLACEHOLDER_PREFIX = "여기에_"  # config.example.yaml 의 빈칸 표시
PLACEHOLDER_HOST_SUFFIX = ".invalid"  # 예시용 가짜 주소
VALID_CAMERA_MODES = ("rtsp", "usb", "file", "mixed")
VALID_FACE_TYPES = ("rtsp", "usb", "file")  # mode 가 mixed 일 때 면마다 고르는 종류
VALID_SSL_MODES = ("disable", "allow", "prefer", "require", "verify-ca", "verify-full")
VALID_LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")


class ConfigError(Exception):
    """설정 파일이 없거나 값이 잘못되었을 때 발생한다. 메시지는 사용자에게 그대로 보여줄 수 있다."""


@dataclass(frozen=True)
class FaceCameraConfig:
    """mode 가 mixed 일 때 면 1개의 카메라 설정. type 에 따라 host, device, path 중 하나만 쓴다."""

    type: str
    host: str = ""  # rtsp: 카메라 주소
    port: int = 0  # rtsp: 포트
    path: str = ""  # rtsp: 영상 경로 / file: 샘플 이미지, 영상, 폴더 경로
    username: str = field(default="", repr=False)  # rtsp
    password: str = field(default="", repr=False)  # rtsp
    device: int = -1  # usb: 장치 번호


@dataclass(frozen=True)
class CameraConfig:
    """카메라 설정."""

    mode: str
    username: str = field(repr=False)
    password: str = field(repr=False)
    hosts: tuple[str, ...]
    rtsp_port: int
    rtsp_path: str
    max_frame_age_ms: int
    sample_dir: Path | None
    usb_devices: tuple[int, ...] = ()  # mode 가 usb 일 때: 면 1~5번의 USB 장치 번호
    usb_width: int = 0  # 0 이면 카메라 기본값
    usb_height: int = 0
    usb_fps: int = 0
    faces: tuple[FaceCameraConfig, ...] = ()  # mode 가 mixed 일 때: 면 1~5번의 카메라 설정

    @property
    def sample_faces(self) -> tuple[int, ...]:
        """실제 카메라가 아닌 샘플 영상을 쓰는 면 번호. (화면에 경고를 띄우는 데 쓴다)"""
        if self.mode == "file":
            return tuple(range(1, NUM_FACES + 1))
        return tuple(face for face, spec in enumerate(self.faces, start=1) if spec.type == "file")


@dataclass(frozen=True)
class DatabaseConfig:
    """PostgreSQL 접속 설정."""

    host: str
    port: int
    name: str
    user: str
    password: str = field(repr=False)
    sslmode: str


@dataclass(frozen=True)
class StorageConfig:
    """이미지와 재전송 대기열 저장 위치."""

    image_root: Path
    outbox_dir: Path


@dataclass(frozen=True)
class UsbConfig:
    """USB 백업/운반 위치. 비워 두면 USB 기능을 쓰지 않는다."""

    path: Path | None


@dataclass(frozen=True)
class RetryConfig:
    """DB 재전송 간격(초)."""

    min_seconds: float
    max_seconds: float


@dataclass(frozen=True)
class InspectionConfig:
    """검사 동작 옵션."""

    allow_missing_faces: bool


@dataclass(frozen=True)
class AlertConfig:
    """경고를 띄우는 기준값."""

    outbox_warn_count: int
    disk_free_warn_gb: int


@dataclass(frozen=True)
class LoggingConfig:
    """로그 저장 위치와 수준."""

    dir: Path
    level: str


@dataclass(frozen=True)
class AiConfig:
    """AI 판정 설정. model_dir 이 None 이면 AI 판정을 쓰지 않는다. (v0.1 의 수집 전용 동작)"""

    model_dir: Path | None = None
    threads: int = 0  # ONNX Runtime 이 쓸 CPU 스레드 수. 0 이면 자동


@dataclass(frozen=True)
class AppConfig:
    """프로그램 전체 설정."""

    camera: CameraConfig
    database: DatabaseConfig
    storage: StorageConfig
    usb: UsbConfig
    retry: RetryConfig
    inspection: InspectionConfig
    alert: AlertConfig
    logging: LoggingConfig
    ai: AiConfig = AiConfig()


def _section(raw: dict[str, Any], name: str) -> dict[str, Any]:
    """최상위 섹션(딕셔너리)을 꺼낸다. 없거나 모양이 다르면 ConfigError."""
    value = raw.get(name)
    if not isinstance(value, dict):
        raise ConfigError(f"설정에 '{name}' 항목이 없거나 형식이 잘못되었습니다")
    return value


def _get(section: dict[str, Any], section_name: str, key: str, expected: type) -> Any:
    """섹션에서 값을 꺼내 타입을 확인한다. bool은 int로 취급하지 않는다."""
    if key not in section:
        raise ConfigError(f"설정 '{section_name}.{key}' 항목이 없습니다")
    value = section[key]
    ok = isinstance(value, expected) and not (expected is int and isinstance(value, bool))
    if expected is float and isinstance(value, int) and not isinstance(value, bool):
        ok = True  # 숫자 2 를 소수 자리 입력으로 인정
    if not ok:
        raise ConfigError(
            f"설정 '{section_name}.{key}' 의 형식이 잘못되었습니다 "
            f"({expected.__name__} 필요, 입력값: {value!r})"
        )
    return value


def _positive(value: float, name: str) -> None:
    """0보다 큰 값인지 확인한다."""
    if value <= 0:
        raise ConfigError(f"설정 '{name}' 은 0보다 커야 합니다 (입력값: {value})")


def _reject_placeholder(value: str, name: str) -> None:
    """예시 파일의 빈칸 표시나 가짜 주소가 그대로 남아 있으면 거부한다."""
    if value.startswith(PLACEHOLDER_PREFIX) or value.endswith(PLACEHOLDER_HOST_SUFFIX):
        raise ConfigError(f"설정 '{name}' 이 예시 값 그대로입니다. config.local.yaml 에 실제 값을 입력하세요")


def _parse_camera(raw: dict[str, Any]) -> CameraConfig:
    """camera 섹션을 읽는다."""
    s = _section(raw, "camera")
    mode = _get(s, "camera", "mode", str)
    if mode not in VALID_CAMERA_MODES:
        raise ConfigError(f"설정 'camera.mode' 는 {VALID_CAMERA_MODES} 중 하나여야 합니다 (입력값: {mode!r})")

    max_age = _get(s, "camera", "max_frame_age_ms", int)
    _positive(max_age, "camera.max_frame_age_ms")
    if mode == "mixed":
        return _parse_mixed_camera(s, max_age)
    if mode == "usb":
        return _parse_usb_camera(s, max_age)

    hosts = _get(s, "camera", "hosts", list)
    if len(hosts) != NUM_FACES or not all(isinstance(h, str) and h for h in hosts):
        raise ConfigError(f"설정 'camera.hosts' 는 비어 있지 않은 주소 {NUM_FACES}개여야 합니다")

    username = _get(s, "camera", "username", str)
    password = _get(s, "camera", "password", str)
    sample_dir_raw = s.get("sample_dir")

    if mode == "rtsp":  # 실제 카메라를 쓸 때만 계정과 주소가 진짜여야 한다
        for name, value in (("camera.username", username), ("camera.password", password)):
            _reject_placeholder(value, name)
        for i, host in enumerate(hosts, start=1):
            _reject_placeholder(host, f"camera.hosts[{i}]")
    else:
        if not sample_dir_raw:
            raise ConfigError("camera.mode 가 file 이면 'camera.sample_dir' 가 필요합니다")

    return CameraConfig(
        mode=mode,
        username=username,
        password=password,
        hosts=tuple(hosts),
        rtsp_port=_get(s, "camera", "rtsp_port", int),
        rtsp_path=_get(s, "camera", "rtsp_path", str),
        max_frame_age_ms=max_age,
        sample_dir=Path(sample_dir_raw) if sample_dir_raw else None,
    )


def _parse_usb_sizes(s: dict[str, Any]) -> dict[str, int]:
    """USB 카메라의 화면 크기와 초당 프레임 수(usb_width, usb_height, usb_fps)를 읽는다. 0 은 카메라 기본값."""
    sizes = {}
    for key in ("usb_width", "usb_height", "usb_fps"):
        value = s.get(key, 0)
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise ConfigError(f"설정 'camera.{key}' 는 0 이상의 정수여야 합니다 (0 은 카메라 기본값). 입력값: {value!r}")
        sizes[key] = value
    if (sizes["usb_width"] > 0) != (sizes["usb_height"] > 0):
        raise ConfigError("설정 'camera.usb_width' 와 'camera.usb_height' 는 함께 입력하거나 함께 비워야 합니다")
    return sizes


def _text(entry: dict[str, Any], key: str, default: str, where: str) -> str:
    """면 설정 항목 하나를 문자열로 읽는다. 없으면 default."""
    value = entry.get(key, default)
    if not isinstance(value, str):
        raise ConfigError(f"설정 '{where}.{key}' 는 문자열이어야 합니다 (입력값: {value!r})")
    return value


def _parse_face_camera(entry: object, index: int, s: dict[str, Any]) -> FaceCameraConfig:
    """mixed 모드의 면 1개 설정을 읽는다. IP 카메라의 계정, 포트, 경로는 면에 없으면 camera 의 공통 값을 쓴다."""
    where = f"camera.faces[{index}]"
    if not isinstance(entry, dict):
        raise ConfigError(f"설정 '{where}' 는 type 등을 가진 항목이어야 합니다")
    kind = entry.get("type")
    if kind not in VALID_FACE_TYPES:
        raise ConfigError(f"설정 '{where}.type' 은 {VALID_FACE_TYPES} 중 하나여야 합니다 (입력값: {kind!r})")

    if kind == "usb":
        device = entry.get("device")
        if not isinstance(device, int) or isinstance(device, bool) or device < 0:
            raise ConfigError(f"설정 '{where}.device' 는 0 이상의 정수(장치 번호)여야 합니다 (입력값: {device!r})")
        return FaceCameraConfig(type="usb", device=device)

    if kind == "file":
        path = _text(entry, "path", "", where)
        if not path:
            raise ConfigError(f"설정 '{where}.path' 가 필요합니다 (샘플 이미지, 영상, 폴더)")
        return FaceCameraConfig(type="file", path=path)

    host = _text(entry, "host", "", where)
    if not host:
        raise ConfigError(f"설정 '{where}.host' 가 필요합니다 (IP 카메라 주소)")
    username = _text(entry, "username", _text(s, "username", "", "camera"), where)
    password = _text(entry, "password", _text(s, "password", "", "camera"), where)
    path = _text(entry, "path", _text(s, "rtsp_path", "", "camera"), where)
    port = entry.get("port", s.get("rtsp_port", 554))
    if not path:
        raise ConfigError(f"설정 '{where}.path' 또는 'camera.rtsp_path' 가 필요합니다 (영상 경로, 예: /stream1)")
    if not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 65535:
        raise ConfigError(f"설정 '{where}.port' 는 1~65535 여야 합니다 (입력값: {port!r})")
    _reject_placeholder(host, f"{where}.host")
    if username or password:
        _reject_placeholder(username, f"{where} 의 계정")
        _reject_placeholder(password, f"{where} 의 비밀번호")
    return FaceCameraConfig(type="rtsp", host=host, port=port, path=path, username=username, password=password)


def _parse_mixed_camera(s: dict[str, Any], max_age: int) -> CameraConfig:
    """mode 가 mixed 일 때의 camera 섹션. 면 5개를 각각 rtsp, usb, file 중 하나로 정한다."""
    entries = _get(s, "camera", "faces", list)
    if len(entries) != NUM_FACES:
        raise ConfigError(f"설정 'camera.faces' 는 면 설정 {NUM_FACES}개여야 합니다 (입력 {len(entries)}개)")
    faces = tuple(_parse_face_camera(entry, i, s) for i, entry in enumerate(entries, start=1))
    devices = [f.device for f in faces if f.type == "usb"]
    if len(set(devices)) != len(devices):
        raise ConfigError("설정 'camera.faces' 의 USB 장치 번호가 서로 겹칩니다")
    sizes = _parse_usb_sizes(s)
    return CameraConfig(
        mode="mixed", username="", password="", hosts=(), rtsp_port=0, rtsp_path="", max_frame_age_ms=max_age,
        sample_dir=None,
        usb_width=sizes["usb_width"], usb_height=sizes["usb_height"], usb_fps=sizes["usb_fps"],
        faces=faces,
    )


def _parse_usb_camera(s: dict[str, Any], max_age: int) -> CameraConfig:
    """mode 가 usb 일 때의 camera 섹션. 주소와 계정은 필요 없고 장치 번호 5개가 필요하다."""
    devices = _get(s, "camera", "usb_devices", list)
    if (
        len(devices) != NUM_FACES
        or not all(isinstance(d, int) and not isinstance(d, bool) and d >= 0 for d in devices)
        or len(set(devices)) != NUM_FACES
    ):
        raise ConfigError(f"설정 'camera.usb_devices' 는 서로 다른 0 이상의 정수(장치 번호) {NUM_FACES}개여야 합니다")
    sizes = _parse_usb_sizes(s)
    sample_dir_raw = s.get("sample_dir")
    return CameraConfig(
        mode="usb", username="", password="", hosts=(), rtsp_port=0, rtsp_path="", max_frame_age_ms=max_age,
        sample_dir=Path(sample_dir_raw) if sample_dir_raw else None,
        usb_devices=tuple(devices), usb_width=sizes["usb_width"], usb_height=sizes["usb_height"], usb_fps=sizes["usb_fps"],
    )


def _parse_database(raw: dict[str, Any]) -> DatabaseConfig:
    """database 섹션을 읽는다."""
    s = _section(raw, "database")
    cfg = DatabaseConfig(
        host=_get(s, "database", "host", str),
        port=_get(s, "database", "port", int),
        name=_get(s, "database", "name", str),
        user=_get(s, "database", "user", str),
        password=_get(s, "database", "password", str),
        sslmode=_get(s, "database", "sslmode", str),
    )
    if not 1 <= cfg.port <= 65535:
        raise ConfigError(f"설정 'database.port' 는 1~65535 이어야 합니다 (입력값: {cfg.port})")
    if cfg.sslmode not in VALID_SSL_MODES:
        raise ConfigError(f"설정 'database.sslmode' 는 {VALID_SSL_MODES} 중 하나여야 합니다")
    _reject_placeholder(cfg.host, "database.host")
    _reject_placeholder(cfg.password, "database.password")
    return cfg


def _parse_rest(raw: dict[str, Any]) -> tuple[StorageConfig, UsbConfig, RetryConfig, InspectionConfig, AlertConfig, LoggingConfig]:
    """camera, database 를 제외한 나머지 섹션을 읽는다."""
    st = _section(raw, "storage")
    storage = StorageConfig(
        image_root=Path(_get(st, "storage", "image_root", str)),
        outbox_dir=Path(_get(st, "storage", "outbox_dir", str)),
    )

    usb_raw = raw.get("usb") or {}
    usb_path = usb_raw.get("path") if isinstance(usb_raw, dict) else None
    usb = UsbConfig(path=Path(usb_path) if usb_path else None)

    rt = _section(raw, "retry")
    retry = RetryConfig(
        min_seconds=float(_get(rt, "retry", "min_seconds", float)),
        max_seconds=float(_get(rt, "retry", "max_seconds", float)),
    )
    _positive(retry.min_seconds, "retry.min_seconds")
    if retry.max_seconds < retry.min_seconds:
        raise ConfigError("설정 'retry.max_seconds' 는 'retry.min_seconds' 이상이어야 합니다")

    ins = _section(raw, "inspection")
    inspection = InspectionConfig(allow_missing_faces=_get(ins, "inspection", "allow_missing_faces", bool))

    al = _section(raw, "alert")
    alert = AlertConfig(
        outbox_warn_count=_get(al, "alert", "outbox_warn_count", int),
        disk_free_warn_gb=_get(al, "alert", "disk_free_warn_gb", int),
    )
    _positive(alert.outbox_warn_count, "alert.outbox_warn_count")
    _positive(alert.disk_free_warn_gb, "alert.disk_free_warn_gb")

    lg = _section(raw, "logging")
    level = _get(lg, "logging", "level", str).upper()
    if level not in VALID_LOG_LEVELS:
        raise ConfigError(f"설정 'logging.level' 은 {VALID_LOG_LEVELS} 중 하나여야 합니다")
    logging_cfg = LoggingConfig(dir=Path(_get(lg, "logging", "dir", str)), level=level)

    return storage, usb, retry, inspection, alert, logging_cfg


def _parse_ai(raw: dict[str, Any]) -> AiConfig:
    """ai 섹션을 읽는다. 섹션이 없거나 model_dir 이 비어 있으면 AI 를 쓰지 않는다."""
    section = raw.get("ai")
    if section is None:
        return AiConfig()
    if not isinstance(section, dict):
        raise ConfigError("설정 'ai' 항목의 형식이 잘못되었습니다")
    model_dir = section.get("model_dir")
    if model_dir is not None and not isinstance(model_dir, str):
        raise ConfigError(f"설정 'ai.model_dir' 는 경로 문자열이어야 합니다 (입력값: {model_dir!r})")
    threads = section.get("threads", 0)
    if not isinstance(threads, int) or isinstance(threads, bool) or threads < 0:
        raise ConfigError(f"설정 'ai.threads' 는 0 이상의 정수여야 합니다 (0 은 자동). 입력값: {threads!r}")
    return AiConfig(model_dir=Path(model_dir) if model_dir else None, threads=threads)


def parse_config(raw: Any) -> AppConfig:
    """yaml 에서 읽은 딕셔너리를 검사해서 AppConfig 로 만든다."""
    if not isinstance(raw, dict):
        raise ConfigError("설정 파일의 최상위가 항목 목록(key: value) 형식이 아닙니다")
    storage, usb, retry, inspection, alert, logging_cfg = _parse_rest(raw)
    return AppConfig(
        camera=_parse_camera(raw),
        database=_parse_database(raw),
        storage=storage,
        usb=usb,
        retry=retry,
        inspection=inspection,
        alert=alert,
        logging=logging_cfg,
        ai=_parse_ai(raw),
    )


def load_config(path: Path) -> AppConfig:
    """설정 파일을 읽어 AppConfig 를 돌려준다. 문제가 있으면 ConfigError."""
    if not path.is_file():
        raise ConfigError(
            f"설정 파일이 없습니다: {path}\n"
            "configs\\config.example.yaml 을 복사해서 config.local.yaml 을 만들고 실제 값을 입력하세요"
        )
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigError(f"설정 파일을 읽을 수 없습니다 (yaml 문법 오류): {path}\n{exc}") from exc
    config = parse_config(raw)
    logger.info("설정을 읽었습니다: %s", path)
    return config
