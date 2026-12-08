"""판정 전에 사진을 손보는 두 가지: 위치 보정(이동)과 검사 영역(ROI) 자르기.

학습할 때와 판정할 때 똑같이 손봐야 하므로, 설정은 모델 폴더의 roi.json 에 함께 저장한다.
roi.json 예: {"roi": [0.1, 0.2, 0.9, 0.8], "align": true}   (roi 는 0~1 로 나타낸 비율)
align 이 true 이면 같은 폴더의 reference.jpg(기준 사진)에 맞춰 사진을 상하좌우로 밀어서 맞춘다.
회전과 크기 변화는 보정하지 않는다. (카메라와 제품 자리를 고정하는 것이 먼저다.)
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

log = logging.getLogger(__name__)

ALIGN_WIDTH = 320       # 위치 계산을 빠르게 하려고 줄여서 본다
MAX_SHIFT = 0.1         # 이보다 크게 어긋났다고 나오면 믿지 않고 보정하지 않는다 (사진 크기의 비율)
MIN_RESPONSE = 0.05     # 위치 계산의 확신도가 이보다 낮으면 보정하지 않는다


@dataclass(frozen=True)
class Roi:
    """검사 영역. 사진 크기에 대한 비율(0~1)로 적는다. (왼쪽, 위, 오른쪽, 아래)"""

    x0: float
    y0: float
    x1: float
    y1: float

    @classmethod
    def from_list(cls, v: list[float]) -> Roi:
        """[x0, y0, x1, y1] 목록에서 만든다. 잘못된 값이면 ValueError."""
        x0, y0, x1, y1 = (float(x) for x in v)
        if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
            raise ValueError(f"검사 영역이 올바르지 않습니다: {v}")
        return cls(x0, y0, x1, y1)

    def to_list(self) -> list[float]:
        """저장용 목록."""
        return [self.x0, self.y0, self.x1, self.y1]

    def box(self, width: int, height: int) -> tuple[int, int, int, int]:
        """실제 픽셀 좌표 (x0, y0, x1, y1). 최소 1픽셀은 남긴다."""
        x0, y0 = int(self.x0 * width), int(self.y0 * height)
        x1, y1 = max(round(self.x1 * width), x0 + 1), max(round(self.y1 * height), y0 + 1)
        return x0, y0, min(x1, width), min(y1, height)

    def crop(self, frame: np.ndarray) -> np.ndarray:
        """사진에서 검사 영역만 잘라 낸다."""
        x0, y0, x1, y1 = self.box(frame.shape[1], frame.shape[0])
        return frame[y0:y1, x0:x1]


def _small_gray(frame: np.ndarray) -> tuple[np.ndarray, float]:
    h, w = frame.shape[:2]
    scale = ALIGN_WIDTH / w
    small = cv2.resize(frame, (ALIGN_WIDTH, max(round(h * scale), 1)), interpolation=cv2.INTER_AREA)
    return np.float32(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)), scale


def align_translation(frame: np.ndarray, reference: np.ndarray) -> tuple[np.ndarray, tuple[float, float]]:
    """frame 을 reference 와 같은 위치가 되도록 상하좌우로 민다. (보정한 사진, (dx, dy 픽셀)) 를 돌려준다.

    위치를 믿을 수 없거나(확신도 낮음) 너무 크게 어긋났으면 사진을 그대로 돌려준다.
    """
    ref_small, _ = _small_gray(reference)
    cur_small, scale = _small_gray(frame)
    if ref_small.shape != cur_small.shape:
        return frame, (0.0, 0.0)
    window = cv2.createHanningWindow(ref_small.shape[::-1], cv2.CV_32F)
    (dx, dy), response = cv2.phaseCorrelate(ref_small, cur_small, window)
    h, w = frame.shape[:2]
    if response < MIN_RESPONSE or abs(dx) > MAX_SHIFT * ref_small.shape[1] \
            or abs(dy) > MAX_SHIFT * ref_small.shape[0]:
        return frame, (0.0, 0.0)
    px, py = dx / scale, dy / scale
    m = np.float32([[1, 0, -px], [0, 1, -py]])
    aligned = cv2.warpAffine(frame, m, (w, h), borderMode=cv2.BORDER_REPLICATE)
    return aligned, (px, py)


class Preprocess:
    """한 면 모델이 쓰는 사진 손보기: (선택) 위치 보정 -> (선택) 영역 자르기."""

    def __init__(self, roi: Roi | None, reference: np.ndarray | None) -> None:
        self.roi = roi
        self.reference = reference  # None 이면 위치 보정을 하지 않는다

    @classmethod
    def load(cls, model_dir: Path) -> Preprocess | None:
        """모델 폴더에서 roi.json(과 reference.jpg)을 읽는다. 아무것도 없으면 None."""
        path = model_dir / "roi.json"
        if not path.exists():
            return None
        try:
            cfg = json.loads(path.read_text(encoding="utf-8"))
            roi = Roi.from_list(cfg["roi"]) if cfg.get("roi") else None
            reference = None
            if cfg.get("align"):
                ref_path = model_dir / "reference.jpg"
                reference = cv2.imdecode(np.fromfile(str(ref_path), np.uint8), cv2.IMREAD_COLOR)
                if reference is None:
                    raise ValueError("reference.jpg 를 읽을 수 없습니다")
        except (OSError, ValueError, KeyError) as e:
            log.error("roi.json 을 읽지 못해 사진 손보기를 쓰지 않습니다: %s (%s)", path, e)
            return None
        return cls(roi, reference) if (roi or reference is not None) else None

    def apply(self, frame: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """(위치 보정한 전체 사진, 영역을 자른 사진)을 돌려준다. 자르지 않으면 둘은 같다."""
        prepared = frame
        if self.reference is not None:
            prepared, _ = align_translation(frame, self.reference)
        return prepared, (self.roi.crop(prepared) if self.roi else prepared)


def save_settings(model_dir: Path, roi: Roi | None, reference: np.ndarray | None) -> None:
    """모델 폴더에 roi.json(과 위치 보정을 쓰면 reference.jpg)을 쓴다. 둘 다 없으면 파일을 지운다."""
    model_dir.mkdir(parents=True, exist_ok=True)
    path = model_dir / "roi.json"
    ref_path = model_dir / "reference.jpg"
    if roi is None and reference is None:
        path.unlink(missing_ok=True)
        ref_path.unlink(missing_ok=True)
        return
    path.write_text(json.dumps({"roi": roi.to_list() if roi else None,
                                "align": reference is not None}), encoding="utf-8")
    if reference is not None:
        ref_path.write_bytes(cv2.imencode(".jpg", reference)[1].tobytes())
