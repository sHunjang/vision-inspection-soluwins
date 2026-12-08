"""AI 가 '이상하다'고 본 위치를 사진 위에 붉게 겹쳐 그린다."""
from __future__ import annotations

import cv2
import numpy as np

from vision_inspection.preprocess import Roi

MAX_WIDTH = 960  # 화면에 보여 주고 저장할 크기. 큰 사진을 그대로 처리하면 느려서 줄인다.


def overlay_result(frame_bgr: np.ndarray, result) -> np.ndarray | None:
    """AI 판정 결과(FaceResult)의 이상 위치를 사진에 겹친다. 이상 위치 지도가 없으면 None.

    위치 보정을 쓴 면은 보정한 사진 위에, 검사 영역을 쓴 면은 그 영역 안에만 겹친다.
    """
    failures = getattr(result, "slot_failures", None)
    if result.anomaly_map is None and not failures:
        return None
    base = result.prepared if result.prepared is not None else frame_bgr
    out = (make_overlay(base, result.anomaly_map, result.threshold, result.roi)
           if result.anomaly_map is not None else base.copy())
    h, w = out.shape[:2]
    for f in failures or []:  # 번호 스티커가 다른 칸은 빨간 네모로 표시
        x0, y0, x1, y1 = f.box
        cv2.rectangle(out, (round(x0 * w), round(y0 * h)), (round(x1 * w), round(y1 * h)),
                      (0, 0, 255), max(w // 600, 2))
    return out


def make_overlay(frame_bgr: np.ndarray, amap: np.ndarray, threshold: float,
                 roi: Roi | None = None) -> np.ndarray:
    """사진 위에 이상 위치를 겹친 그림을 만든다.

    amap 이 임계값의 60% 를 넘는 곳부터 색이 생기고, 임계값을 넘으면 진한 붉은색이 된다.
    정상 부분은 원래 사진 그대로 남는다. roi 가 있으면 amap 은 그 영역 안의 것이므로
    영역에만 겹치고, 영역의 테두리를 얇은 선으로 표시한다.
    """
    h, w = frame_bgr.shape[:2]
    if w > MAX_WIDTH:
        frame_bgr = cv2.resize(frame_bgr, (MAX_WIDTH, round(h * MAX_WIDTH / w)),
                               interpolation=cv2.INTER_AREA)
    if roi is None:
        return _blend(frame_bgr, amap, threshold)
    out = frame_bgr.copy()
    x0, y0, x1, y1 = roi.box(out.shape[1], out.shape[0])
    out[y0:y1, x0:x1] = _blend(out[y0:y1, x0:x1], amap, threshold)
    cv2.rectangle(out, (x0, y0), (x1 - 1, y1 - 1), (200, 200, 200), 1)
    return out


def _blend(frame_bgr: np.ndarray, amap: np.ndarray, threshold: float) -> np.ndarray:
    """frame_bgr 전체에 amap 을 겹친다."""
    h, w = frame_bgr.shape[:2]
    big = cv2.GaussianBlur(cv2.resize(amap.astype(np.float32), (w, h),
                                      interpolation=cv2.INTER_CUBIC), (0, 0), sigmaX=max(w / 120, 1))
    thr = max(threshold, 1e-6)
    alpha = np.clip((big - 0.6 * thr) / (0.5 * thr), 0.0, 1.0)[..., None] * 0.65
    level = np.clip(big / (1.4 * thr), 0.0, 1.0)
    color = cv2.applyColorMap((level * 255).astype(np.uint8), cv2.COLORMAP_JET).astype(np.float32)
    out = frame_bgr.astype(np.float32) * (1 - alpha) + color * alpha
    return out.astype(np.uint8)
