"""설정(CameraConfig)에 맞는 프레임 공급원 5개를 만든다.

mode 가 file 이면 샘플 영상(FileSource), rtsp 이면 IP 카메라(RtspSource), usb 이면 USB 카메라(UsbSource)를 쓴다.
mixed 이면 면마다 설정(faces)의 종류에 따라 위 셋을 섞어 쓴다.
"""

from __future__ import annotations

import logging
from pathlib import Path

from vision_inspection.camera.base import FrameSource
from vision_inspection.camera.file_source import (
    IMAGE_SUFFIXES,
    VIDEO_SUFFIXES,
    FileSource,
)
from vision_inspection.camera.rtsp_source import RtspSource, build_rtsp_url
from vision_inspection.camera.usb_source import UsbSource
from vision_inspection.config import CameraConfig, FaceCameraConfig
from vision_inspection.domain.models import NUM_FACES

logger = logging.getLogger(__name__)

SAMPLE_FPS = 10.0


def resolve_sample_path(sample_dir: Path, face: int) -> Path:
    """면의 샘플 경로를 찾는다: `face<N>` 폴더, 없으면 이름이 `face<N>` 인 이미지/영상 파일.

    아무것도 없으면 `face<N>` 폴더 경로를 그대로 돌려준다. (공급원이 '연결 끊김'으로 처리한다)
    """
    folder = sample_dir / f"face{face}"
    if folder.is_dir():
        return folder
    for suffix in sorted(IMAGE_SUFFIXES | VIDEO_SUFFIXES):
        candidate = sample_dir / f"face{face}{suffix}"
        if candidate.is_file():
            return candidate
    return folder


def build_sources(config: CameraConfig) -> list[FrameSource]:
    """설정에 맞는 프레임 공급원을 면 1~5번 순서로 만든다."""
    if config.mode == "file":
        if config.sample_dir is None:
            raise ValueError("camera.mode 가 file 이면 sample_dir 가 필요합니다")
        sources: list[FrameSource] = []
        for face in range(1, NUM_FACES + 1):
            path = resolve_sample_path(config.sample_dir, face)
            if not path.exists():
                logger.warning("면 %d 샘플이 없습니다: %s", face, path)
            sources.append(FileSource(face, path, fps=SAMPLE_FPS))
        return sources
    if config.mode == "rtsp":
        if len(config.hosts) != NUM_FACES:
            raise ValueError(f"camera.hosts 는 {NUM_FACES}개여야 합니다")
        return [_rtsp_source(config, face, host) for face, host in enumerate(config.hosts, start=1)]
    if config.mode == "usb":
        if len(config.usb_devices) != NUM_FACES:
            raise ValueError(f"camera.usb_devices 는 {NUM_FACES}개여야 합니다")
        return [
            UsbSource(face, index, config.usb_width, config.usb_height, config.usb_fps)
            for face, index in enumerate(config.usb_devices, start=1)
        ]
    if config.mode == "mixed":
        if len(config.faces) != NUM_FACES:
            raise ValueError(f"camera.faces 는 {NUM_FACES}개여야 합니다")
        return [_mixed_source(config, face, spec) for face, spec in enumerate(config.faces, start=1)]
    raise ValueError(f"알 수 없는 camera.mode 입니다: {config.mode!r} (rtsp, usb, file, mixed)")


def _mixed_source(config: CameraConfig, face: int, spec: FaceCameraConfig) -> FrameSource:
    """mixed 모드에서 면 1개의 공급원. 종류에 따라 IP 카메라, USB 카메라, 샘플 영상 중 하나를 만든다."""
    if spec.type == "rtsp":
        url = build_rtsp_url(spec.username, spec.password, spec.host, spec.port, spec.path)
        return RtspSource(face, url, build_rtsp_url("", "", spec.host, spec.port, spec.path))
    if spec.type == "usb":
        return UsbSource(face, spec.device, config.usb_width, config.usb_height, config.usb_fps)
    if spec.type == "file":
        path = Path(spec.path)
        if not path.exists():
            logger.warning("면 %d 샘플이 없습니다: %s", face, path)
        return FileSource(face, path, fps=SAMPLE_FPS)
    raise ValueError(f"알 수 없는 면 종류입니다: {spec.type!r} (rtsp, usb, file)")


def _rtsp_source(config: CameraConfig, face: int, host: str) -> RtspSource:
    """면 1개의 RTSP 공급원. 로그에 쓰는 이름에는 계정과 비밀번호를 넣지 않는다."""
    url = build_rtsp_url(config.username, config.password, host, config.rtsp_port, config.rtsp_path)
    safe_name = build_rtsp_url("", "", host, config.rtsp_port, config.rtsp_path)
    return RtspSource(face, url, safe_name)
