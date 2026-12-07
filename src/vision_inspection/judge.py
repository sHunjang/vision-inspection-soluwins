"""ONNX 모델로 사진의 '이상 점수'를 계산하고 OK/NG 를 정한다. (현장 PC용: PyTorch 없이 동작)

점수는 정상과 다를수록 커진다. 임계값 이상이면 NG.
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort

log = logging.getLogger(__name__)

INPUT_SIZE = 256  # 학습할 때와 같은 크기여야 한다


@dataclass
class FaceResult:
    """한 면의 AI 판정 결과."""

    score: float
    result: str  # "OK" 또는 "NG"
    seconds: float


class FaceJudge:
    """한 제품의 한 면 모델. model.onnx 와 threshold.json 이 든 폴더에서 읽는다."""

    def __init__(self, model_dir: Path) -> None:
        model = model_dir / "model.onnx"
        if not model.exists():
            raise FileNotFoundError(f"모델 파일이 없습니다: {model}")
        self.session = ort.InferenceSession(str(model), providers=["CPUExecutionProvider"])
        th = model_dir / "threshold.json"
        if not th.exists():
            raise FileNotFoundError(f"임계값 파일이 없습니다: {th}")
        self.threshold = float(json.loads(th.read_text(encoding="utf-8"))["threshold"])
        self.input_name = self.session.get_inputs()[0].name

    def score(self, frame_bgr: np.ndarray) -> float:
        """사진 한 장의 이상 점수를 돌려준다."""
        rgb = cv2.cvtColor(cv2.resize(frame_bgr, (INPUT_SIZE, INPUT_SIZE)), cv2.COLOR_BGR2RGB)
        x = (rgb.astype(np.float32) / 255.0).transpose(2, 0, 1)[None]
        return float(self.session.run(None, {self.input_name: x})[0][0, 0])

    def judge(self, frame_bgr: np.ndarray) -> FaceResult:
        """점수를 임계값과 비교해 OK/NG 를 정한다."""
        t0 = time.perf_counter()
        s = self.score(frame_bgr)
        return FaceResult(s, "NG" if s >= self.threshold else "OK", time.perf_counter() - t0)


class ProductJudge:
    """models/<제품>/<면>/ 폴더들을 필요할 때 읽어서 면마다 판정한다."""

    def __init__(self, models_dir: Path) -> None:
        self.models_dir = models_dir
        self._cache: dict[tuple[str, str], FaceJudge | None] = {}

    def _get(self, product: str, face: str) -> FaceJudge | None:
        key = (product, face)
        if key not in self._cache:
            folder = self.models_dir / product / face
            try:
                self._cache[key] = FaceJudge(folder)
            except (FileNotFoundError, OSError, ValueError):
                log.warning("모델 없음(또는 읽기 실패): %s", folder)
                self._cache[key] = None
        return self._cache[key]

    def judge(self, product: str, frames: dict[str, np.ndarray]) -> dict[str, FaceResult]:
        """찍힌 면마다 판정한다. 모델이 없는 면은 결과에서 빠진다."""
        out: dict[str, FaceResult] = {}
        for face, frame in frames.items():
            fj = self._get(product, face)
            if fj is not None:
                out[face] = fj.judge(frame)
        return out


def overall(results: dict[str, FaceResult]) -> str | None:
    """한 면이라도 NG 면 NG. 판정한 면이 하나도 없으면 None."""
    if not results:
        return None
    return "NG" if any(r.result == "NG" for r in results.values()) else "OK"


def choose_threshold(normal: list[float], abnormal: list[float] | None = None) -> float:
    """임계값을 고른다.

    불량 점수가 있으면 정상 최고점과 불량 최저점의 한가운데.
    없으면 정상 최고점의 1.3배(임시값. 불량 사진으로 다시 정해야 한다).
    """
    top = max(normal)
    if abnormal:
        return (top + min(abnormal)) / 2 if min(abnormal) > top else top * 1.1
    return top * 1.3
