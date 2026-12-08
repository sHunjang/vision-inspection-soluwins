"""사진 품질(밝기, 초점)을 검사한다. 품질이 나쁜 사진은 AI 판정에 쓰지 않는다.

조명이 나가거나 초점이 흐려진 사진을 AI 에 넣으면 정상 제품도 NG 로 나오기 때문이다.
기준값은 카메라와 조명마다 달라서 설정(config.local.yaml 의 quality)으로 바꿀 수 있다.
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

CHECK_WIDTH = 320  # 계산을 빠르게 하려고 이 가로 크기로 줄여서 본다


@dataclass
class QualityLimits:
    """품질 기준. 밝기는 0~255 평균, 선명도는 라플라시안 분산(클수록 또렷함)."""

    dark: float = 40.0     # 평균 밝기가 이보다 낮으면 '너무 어두움'
    bright: float = 220.0  # 평균 밝기가 이보다 높으면 '너무 밝음'
    blur: float = 30.0     # 선명도가 이보다 낮으면 '초점 흐림'

    @classmethod
    def from_config(cls, cfg: dict | None) -> QualityLimits:
        """설정의 quality 항목에서 기준을 읽는다. 없는 값은 기본값을 쓴다."""
        cfg = cfg or {}
        base = cls()
        return cls(float(cfg.get("dark", base.dark)), float(cfg.get("bright", base.bright)),
                   float(cfg.get("blur", base.blur)))


def measure(frame_bgr: np.ndarray) -> tuple[float, float]:
    """(평균 밝기, 선명도)를 잰다."""
    h, w = frame_bgr.shape[:2]
    small = cv2.resize(frame_bgr, (CHECK_WIDTH, max(round(h * CHECK_WIDTH / w), 1)),
                       interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    return float(gray.mean()), float(cv2.Laplacian(gray, cv2.CV_64F).var())


def check_quality(frame_bgr: np.ndarray, limits: QualityLimits | None = None) -> str | None:
    """문제가 없으면 None, 있으면 이유(한글 한 줄)를 돌려준다."""
    limits = limits or QualityLimits()
    brightness, sharpness = measure(frame_bgr)
    if brightness < limits.dark:
        return "너무 어두움"
    if brightness > limits.bright:
        return "너무 밝음"
    if sharpness < limits.blur:
        return "초점 흐림"
    return None


def check_all(frames: dict[str, np.ndarray], limits: QualityLimits | None = None) -> dict[str, str]:
    """면마다 검사해서 문제가 있는 면만 {면: 이유} 로 돌려준다."""
    out = {}
    for face, frame in frames.items():
        issue = check_quality(frame, limits)
        if issue:
            out[face] = issue
    return out
