"""ONNX Runtime(CPU)으로 면별 이상 탐지 모델을 실행한다.

모델 약속 (개발 PC 에서 변환할 때 맞춘다)
- 입력 1개: float32, 모양 [1, 3, 높이, 넓이], RGB, 0~1 로 나눈 뒤 mean/std 로 정규화
- 출력: 이상 점수. 숫자 1개이거나 이상 지도(여러 값)이면 그중 **최댓값**을 점수로 쓴다. 클수록 이상.
- 기준값(threshold)과 입력 크기, 정규화 값은 model.json 에 적는다. (loader.py)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort

from vision_inspection.inference.base import FaceVerdict, InferenceResult, ModelError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class FaceModelSpec:
    """면 1개 모델의 설정 (model.json 내용)."""

    onnx_path: Path
    input_height: int
    input_width: int
    mean: tuple[float, float, float]
    std: tuple[float, float, float]
    threshold: float
    score_output: int  # 출력이 여러 개일 때 점수로 쓸 출력의 번호
    version: str


class FaceModel:
    """면 1개의 ONNX 모델. 세션은 만들 때 한 번만 읽는다."""

    def __init__(self, face: int, spec: FaceModelSpec, threads: int = 0) -> None:
        """threads 가 0 이면 ONNX Runtime 이 정한다. 모델을 읽지 못하면 ModelError."""
        self.face = face
        self.spec = spec
        options = ort.SessionOptions()
        if threads > 0:
            options.intra_op_num_threads = threads
        try:
            self._session = ort.InferenceSession(str(spec.onnx_path), options, providers=["CPUExecutionProvider"])
        except Exception as exc:  # onnxruntime 은 여러 종류의 예외를 낸다
            raise ModelError(f"면 {face} 모델을 읽지 못했습니다 ({spec.onnx_path.name}): {exc}") from exc
        inputs = self._session.get_inputs()
        if len(inputs) != 1:
            raise ModelError(f"면 {face} 모델의 입력은 1개여야 합니다 (현재 {len(inputs)}개)")
        self._input_name = inputs[0].name
        if spec.score_output >= len(self._session.get_outputs()):
            raise ModelError(f"면 {face} 모델에 {spec.score_output}번 출력이 없습니다")

    def preprocess(self, image: np.ndarray) -> np.ndarray:
        """BGR 이미지를 모델 입력(1×3×H×W, 정규화된 RGB)으로 바꾼다."""
        if not isinstance(image, np.ndarray) or image.ndim != 3 or image.shape[2] != 3:
            raise ValueError(f"면 {self.face}: 3채널 이미지가 필요합니다")
        s = self.spec
        resized = cv2.resize(image, (s.input_width, s.input_height), interpolation=cv2.INTER_AREA)
        rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
        normalized = (rgb - np.array(s.mean, np.float32)) / np.array(s.std, np.float32)
        return np.ascontiguousarray(normalized.transpose(2, 0, 1)[None], dtype=np.float32)

    def score(self, image: np.ndarray) -> float:
        """이미지 1장의 원래 이상 점수. 숫자가 아니면(NaN) ValueError."""
        outputs = self._session.run(None, {self._input_name: self.preprocess(image)})
        value = float(np.max(outputs[self.spec.score_output]))
        if not np.isfinite(value):
            raise ValueError(f"면 {self.face}: 모델이 올바르지 않은 점수를 냈습니다")
        return value


class OnnxInferencer:
    """면별 모델을 모아 검사 1건을 판정한다."""

    def __init__(self, models: dict[int, FaceModel]) -> None:
        """models 는 면 번호별 모델. 비어 있으면 ModelError."""
        if not models:
            raise ModelError("사용할 수 있는 모델이 없습니다")
        self._models = models
        versions = sorted({m.spec.version for m in models.values()})
        self.model_version = "+".join(versions)

    @property
    def faces(self) -> tuple[int, ...]:
        """모델이 있는 면."""
        return tuple(sorted(self._models))

    def predict(self, images: dict[int, np.ndarray]) -> InferenceResult:
        """면별로 점수를 구해 판정한다. 모델이 없는 면은 건너뛴다. 한 면이라도 실패하면 예외를 낸다(일부 면만의 결과로 OK 를 내지 않기 위해)."""
        verdicts = {}
        for face, model in self._models.items():
            image = images.get(face)
            if image is None:
                continue
            verdicts[face] = FaceVerdict(face, model.score(image), model.spec.threshold)
        if not verdicts:
            raise ValueError("판정할 수 있는 면이 없습니다")
        return InferenceResult(self.model_version, verdicts)
