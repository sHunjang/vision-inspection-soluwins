"""설정(CameraConfig)에 맞는 프레임 공급원 5개를 만든다.

mode 가 file 이면 샘플 영상(FileSource), rtsp 이면 실제 카메라(RtspSource, 3-8에서 구현)를 쓴다.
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
from vision_inspection.config import CameraConfig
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
    raise NotImplementedError("rtsp 카메라는 3-8단계에서 구현합니다. 지금은 camera.mode 를 file 로 쓰세요")
