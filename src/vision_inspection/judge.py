"""ONNX 모델로 사진의 '이상 점수'를 계산하고 OK/NG 를 정한다. (현장 PC용: PyTorch 없이 동작)

점수는 정상과 다를수록 커진다. 임계값 이상이면 NG.
"""
from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort

from vision_inspection.preprocess import Preprocess, Roi
from vision_inspection.slots import SlotChecker, SlotFailure

log = logging.getLogger(__name__)

INPUT_SIZE = 256  # 학습할 때와 같은 크기여야 한다


@dataclass
class FaceResult:
    """한 면의 AI 판정 결과."""

    score: float
    result: str  # "OK" 또는 "NG"
    seconds: float
    threshold: float = 0.0
    anomaly_map: np.ndarray | None = None  # 픽셀별 이상 정도 (256x256). 모델에 없으면 None
    model_version: str = ""  # 판정에 쓴 모델 파일의 짧은 식별 코드
    prepared: np.ndarray | None = None  # 위치 보정을 한 전체 사진 (보정을 안 쓰면 None)
    roi: Roi | None = None              # 검사 영역 (안 쓰면 None). 이상 위치 지도는 이 영역 안의 것이다
    slot_failures: list[SlotFailure] | None = None  # 번호 스티커 칸 검사에서 걸린 칸 (검사 안 하면 None)


def model_version(model_path: Path) -> str:
    """모델 파일의 짧은 식별 코드(8자리)를 만든다. 파일이 바뀌면 코드도 바뀐다.

    큰 파일을 통째로 읽지 않도록 크기와 앞뒤 1MB 만 본다.
    """
    size = model_path.stat().st_size
    h = hashlib.blake2b(str(size).encode(), digest_size=8)
    with model_path.open("rb") as f:
        h.update(f.read(1_000_000))
        f.seek(max(size - 1_000_000, 0))
        h.update(f.read(1_000_000))
    return h.hexdigest()[:8]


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
        self.version = model_version(model)
        self.pre = Preprocess.load(model_dir)  # 학습 때 정한 위치 보정, 검사 영역 (없으면 None)
        self.slots = SlotChecker.load(model_dir)  # 번호 스티커 칸 검사 (설정 없으면 None)
        self.input_name = self.session.get_inputs()[0].name
        self.output_names = [o.name for o in self.session.get_outputs()]

    def run(self, frame_bgr: np.ndarray) -> tuple[float, np.ndarray | None, np.ndarray | None]:
        """사진 한 장의 (이상 점수, 이상 위치 지도, 위치 보정한 전체 사진)을 돌려준다.

        지도가 없는 모델이면 지도는 None, 위치 보정을 안 쓰면 세 번째 값은 None.
        """
        prepared = None
        if self.pre is not None:
            full, frame_bgr = self.pre.apply(frame_bgr)
            prepared = full if self.pre.reference is not None else None
        rgb = cv2.cvtColor(cv2.resize(frame_bgr, (INPUT_SIZE, INPUT_SIZE)), cv2.COLOR_BGR2RGB)
        x = (rgb.astype(np.float32) / 255.0).transpose(2, 0, 1)[None]
        out = dict(zip(self.output_names, self.session.run(None, {self.input_name: x}),
                       strict=True))
        amap = out.get("anomaly_map")
        return float(out["pred_score"][0, 0]), (amap[0, 0] if amap is not None else None), prepared

    def score(self, frame_bgr: np.ndarray) -> float:
        """사진 한 장의 이상 점수를 돌려준다."""
        return self.run(frame_bgr)[0]

    def judge(self, frame_bgr: np.ndarray) -> FaceResult:
        """점수를 임계값과 비교해 OK/NG 를 정한다."""
        t0 = time.perf_counter()
        s, amap, prepared = self.run(frame_bgr)
        failures = None
        if self.slots is not None:
            failures = self.slots.check(prepared if prepared is not None else frame_bgr)
        ng = s >= self.threshold or bool(failures)
        return FaceResult(s, "NG" if ng else "OK",
                          time.perf_counter() - t0, self.threshold, amap, self.version, prepared,
                          self.pre.roi if self.pre is not None else None, failures)


MAX_PRODUCTS = 3  # 메모리에 올려 두는 제품 수. 모델 하나가 약 180MB 라 제품 25개 x 5면을 모두 올리면 메모리가 모자란다


class ProductJudge:
    """models/<제품>/<면>/ 폴더들을 필요할 때 읽어서 면마다 판정한다.

    제품이 여러 종류 섞이므로, 최근에 쓴 MAX_PRODUCTS 개 제품의 모델만 메모리에 둔다.
    """

    def __init__(self, models_dir: Path) -> None:
        self.models_dir = models_dir
        self._cache: dict[tuple[str, str], FaceJudge | None] = {}
        self._recent: list[str] = []  # 오래 안 쓴 제품이 앞에 온다
        self._lock = threading.Lock()  # 미리 읽기(다른 스레드)와 판정이 같은 모델을 두 번 읽지 않게

    def _touch(self, product: str) -> None:
        """product 를 가장 최근에 쓴 것으로 적고, 넘치는 오래된 제품의 모델은 메모리에서 버린다."""
        if product in self._recent:
            self._recent.remove(product)
        self._recent.append(product)
        while len(self._recent) > MAX_PRODUCTS:
            old = self._recent.pop(0)
            for key in [k for k in self._cache if k[0] == old]:
                del self._cache[key]
            log.info("메모리 정리: 제품 %s 의 모델을 내림", old)

    def reload(self) -> None:
        """읽어 둔 모델과 임계값을 버리고 다음 판정 때 파일에서 다시 읽게 한다. (임계값을 바꾼 뒤 사용)"""
        self._cache.clear()
        self._recent.clear()

    def _get(self, product: str, face: str) -> FaceJudge | None:
        key = (product, face)
        with self._lock:
            if key not in self._cache:
                folder = self.models_dir / product / face
                try:
                    self._cache[key] = FaceJudge(folder)
                except (FileNotFoundError, OSError, ValueError):
                    log.warning("모델 없음(또는 읽기 실패): %s", folder)
                    self._cache[key] = None
            return self._cache[key]

    def preload(self, product: str, faces: tuple[str, ...]) -> int:
        """제품의 모델을 미리 읽어 둔다. (첫 검사가 느려지지 않게) 읽은 모델 수를 돌려준다.

        모델 폴더가 없는 면은 건너뛴다. 시간이 걸리므로 화면과 다른 스레드에서 부른다.
        """
        with self._lock:
            self._touch(product)
        n = 0
        for face in faces:
            if (self.models_dir / product / face).is_dir() and self._get(product, face) is not None:
                n += 1
        log.info("모델 미리 읽기: %s (%d면)", product, n)
        return n

    def judge(self, product: str, frames: dict[str, np.ndarray]) -> dict[str, FaceResult]:
        """찍힌 면마다 판정한다. 모델이 없는 면은 결과에서 빠진다."""
        out: dict[str, FaceResult] = {}
        with self._lock:
            self._touch(product)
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
