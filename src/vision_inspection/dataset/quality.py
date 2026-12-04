"""이미지 품질 검사. AI 는 나쁜 이미지를 그대로 배우므로, 학습 전에 문제 있는 이미지를 걸러낸다.

검사 항목: 읽을 수 없음, 너무 어두움/밝음, 초점이 흐림(흔들림), 같은 면의 다른 이미지와 크기가 다름, 완전히 같은 파일(중복).
기준값은 카메라와 조명에 따라 달라지므로 QualityLimits 로 조절할 수 있다. (처음에는 느슨하게 두고 현장 이미지를 보며 조정)
"""

from __future__ import annotations

import hashlib
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path

import cv2
import numpy as np

PROBLEM_UNREADABLE = "읽을 수 없음"
PROBLEM_DARK = "너무 어두움"
PROBLEM_BRIGHT = "너무 밝음"
PROBLEM_BLURRY = "초점 흐림"
PROBLEM_SIZE = "크기 다름"
PROBLEM_DUPLICATE = "중복"


@dataclass(frozen=True)
class QualityLimits:
    """품질 기준. 평균 밝기는 0~255, 선명도는 라플라시안 분산(클수록 선명)."""

    min_brightness: float = 25.0
    max_brightness: float = 235.0
    min_sharpness: float = 15.0


@dataclass(frozen=True)
class ImageQuality:
    """이미지 1장의 측정값과 문제 목록."""

    width: int
    height: int
    brightness: float
    sharpness: float
    digest: str  # 파일 내용의 해시. 같으면 같은 파일
    problems: tuple[str, ...]


UNREADABLE = ImageQuality(0, 0, 0.0, 0.0, "", (PROBLEM_UNREADABLE,))


def assess_image(path: Path, limits: QualityLimits = QualityLimits()) -> ImageQuality:
    """이미지 1장을 측정한다. (한글 경로에서도 되도록 바이트로 읽는다) 읽을 수 없으면 UNREADABLE."""
    try:
        data = np.fromfile(path, dtype=np.uint8)
        image = cv2.imdecode(data, cv2.IMREAD_COLOR) if data.size else None
    except OSError:
        return UNREADABLE
    if image is None:
        return UNREADABLE
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    brightness = float(gray.mean())
    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    problems = []
    if brightness < limits.min_brightness:
        problems.append(PROBLEM_DARK)
    if brightness > limits.max_brightness:
        problems.append(PROBLEM_BRIGHT)
    if sharpness < limits.min_sharpness:
        problems.append(PROBLEM_BLURRY)
    return ImageQuality(
        width=image.shape[1], height=image.shape[0], brightness=brightness, sharpness=sharpness,
        digest=hashlib.sha1(data.tobytes()).hexdigest(), problems=tuple(problems),
    )


def add_group_problems(items: list[tuple[int, ImageQuality]]) -> list[ImageQuality]:
    """여러 장을 함께 봐야 알 수 있는 문제를 더한다. items 는 (면 번호, 측정값) 목록이고, 같은 순서로 돌려준다.
    - 같은 면에서 가장 흔한 크기와 다른 이미지는 '크기 다름'
    - 같은 내용의 파일이 이미 앞에 있으면 '중복' (첫 번째는 유지)"""
    common: dict[int, tuple[int, int]] = {}
    for face in {face for face, _ in items}:
        sizes = Counter((q.width, q.height) for f, q in items if f == face and q.width > 0)
        if sizes:
            common[face] = sizes.most_common(1)[0][0]
    seen: set[str] = set()
    result = []
    for face, quality in items:
        extra = []
        if quality.width > 0 and (quality.width, quality.height) != common.get(face):
            extra.append(PROBLEM_SIZE)
        if quality.digest:
            if quality.digest in seen:
                extra.append(PROBLEM_DUPLICATE)
            seen.add(quality.digest)
        result.append(replace(quality, problems=quality.problems + tuple(extra)) if extra else quality)
    return result
