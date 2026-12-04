"""모델 폴더를 읽어 추론기를 만든다.

폴더 구조 (저장소 밖 ..\vision-models\\ 아래, 경로는 설정 ai.model_dir):
    <model_dir>/face1/model.onnx
    <model_dir>/face1/model.json
    <model_dir>/face2/ ...

model.json 예시:
    {"version": "v1", "threshold": 0.42, "input_size": [256, 256],
     "mean": [0.485, 0.456, 0.406], "std": [0.229, 0.224, 0.225], "score_output": 0}
version, threshold, input_size 는 필수이고 나머지는 생략하면 위 예시 값이다.
면 폴더가 없는 면은 AI 판정을 하지 않는다. 폴더는 있는데 내용이 잘못되었으면 ModelError (조용히 무시하지 않는다).
"""

from __future__ import annotations

import json
import logging
import math
from pathlib import Path

from vision_inspection.domain.models import NUM_FACES
from vision_inspection.inference.base import ModelError
from vision_inspection.inference.onnx_runtime import (
    FaceModel,
    FaceModelSpec,
    OnnxInferencer,
)

logger = logging.getLogger(__name__)

MODEL_FILE = "model.onnx"
META_FILE = "model.json"
DEFAULT_MEAN = (0.485, 0.456, 0.406)
DEFAULT_STD = (0.229, 0.224, 0.225)


def _positive_number(value: object, name: str, face: int) -> float:
    """0보다 큰 유한한 숫자인지 확인한다."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise ModelError(f"면 {face} {META_FILE} 의 '{name}' 은 0보다 큰 숫자여야 합니다 (입력값: {value!r})")
    return float(value)


def _triple(meta: dict, key: str, default: tuple[float, float, float], face: int) -> tuple[float, float, float]:
    """숫자 3개 목록을 읽는다. 없으면 기본값."""
    raw = meta.get(key, list(default))
    if not isinstance(raw, list) or len(raw) != 3 or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in raw):
        raise ModelError(f"면 {face} {META_FILE} 의 '{key}' 는 숫자 3개여야 합니다")
    return float(raw[0]), float(raw[1]), float(raw[2])


def read_spec(face: int, folder: Path) -> FaceModelSpec:
    """면 폴더의 model.json 을 읽고 검사한다."""
    onnx_path, meta_path = folder / MODEL_FILE, folder / META_FILE
    if not onnx_path.is_file():
        raise ModelError(f"면 {face} 폴더에 {MODEL_FILE} 가 없습니다: {folder}")
    if not meta_path.is_file():
        raise ModelError(f"면 {face} 폴더에 {META_FILE} 가 없습니다: {folder}")
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ModelError(f"면 {face} {META_FILE} 를 읽지 못했습니다: {exc}") from exc
    if not isinstance(meta, dict):
        raise ModelError(f"면 {face} {META_FILE} 의 형식이 잘못되었습니다")
    version = meta.get("version")
    if not isinstance(version, str) or not version.strip():
        raise ModelError(f"면 {face} {META_FILE} 에 'version' 이 필요합니다")
    size = meta.get("input_size")
    if not isinstance(size, list) or len(size) != 2:
        raise ModelError(f"면 {face} {META_FILE} 의 'input_size' 는 [높이, 넓이] 여야 합니다")
    score_output = meta.get("score_output", 0)
    if isinstance(score_output, bool) or not isinstance(score_output, int) or score_output < 0:
        raise ModelError(f"면 {face} {META_FILE} 의 'score_output' 은 0 이상의 정수여야 합니다")
    return FaceModelSpec(
        onnx_path=onnx_path,
        input_height=int(_positive_number(size[0], "input_size[0]", face)),
        input_width=int(_positive_number(size[1], "input_size[1]", face)),
        mean=_triple(meta, "mean", DEFAULT_MEAN, face),
        std=_triple(meta, "std", DEFAULT_STD, face),
        threshold=_positive_number(meta.get("threshold"), "threshold", face),
        score_output=score_output,
        version=version.strip(),
    )


def load_inferencer(model_dir: Path, threads: int = 0) -> OnnxInferencer:
    """모델 폴더에서 면별 모델을 읽어 추론기를 만든다. 폴더나 내용이 잘못되었으면 ModelError."""
    if not model_dir.is_dir():
        raise ModelError(f"모델 폴더를 찾을 수 없습니다: {model_dir}")
    models: dict[int, FaceModel] = {}
    for face in range(1, NUM_FACES + 1):
        folder = model_dir / f"face{face}"
        if not folder.is_dir():
            logger.info("면 %d 모델 폴더가 없어 이 면은 AI 판정을 하지 않습니다", face)
            continue
        models[face] = FaceModel(face, read_spec(face, folder), threads)
        logger.info("면 %d 모델을 읽었습니다 (버전 %s)", face, models[face].spec.version)
    if not models:
        raise ModelError(f"모델 폴더에 face1~face{NUM_FACES} 폴더가 없습니다: {model_dir}")
    return OnnxInferencer(models)
