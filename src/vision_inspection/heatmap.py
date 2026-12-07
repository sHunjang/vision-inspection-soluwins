"""AI 가 '이상하다'고 본 위치를 사진 위에 붉게 겹쳐 그린다."""
from __future__ import annotations

import cv2
import numpy as np

MAX_WIDTH = 960  # 화면에 보여 주고 저장할 크기. 큰 사진을 그대로 처리하면 느려서 줄인다.


def make_overlay(frame_bgr: np.ndarray, amap: np.ndarray, threshold: float) -> np.ndarray:
    """사진 위에 이상 위치를 겹친 그림을 만든다.

    amap 이 임계값의 60% 를 넘는 곳부터 색이 생기고, 임계값을 넘으면 진한 붉은색이 된다.
    정상 부분은 원래 사진 그대로 남는다.
    """
    h, w = frame_bgr.shape[:2]
    if w > MAX_WIDTH:
        frame_bgr = cv2.resize(frame_bgr, (MAX_WIDTH, round(h * MAX_WIDTH / w)),
                               interpolation=cv2.INTER_AREA)
        h, w = frame_bgr.shape[:2]
    big = cv2.GaussianBlur(cv2.resize(amap.astype(np.float32), (w, h),
                                      interpolation=cv2.INTER_CUBIC), (0, 0), sigmaX=max(w / 120, 1))
    thr = max(threshold, 1e-6)
    alpha = np.clip((big - 0.6 * thr) / (0.5 * thr), 0.0, 1.0)[..., None] * 0.65
    level = np.clip(big / (1.4 * thr), 0.0, 1.0)
    color = cv2.applyColorMap((level * 255).astype(np.uint8), cv2.COLORMAP_JET).astype(np.float32)
    out = frame_bgr.astype(np.float32) * (1 - alpha) + color * alpha
    return out.astype(np.uint8)
