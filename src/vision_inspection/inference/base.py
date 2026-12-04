"""추론기가 지켜야 할 약속과 결과 모양. 검사 흐름(core)은 이 약속만 알고, ONNX 인지 아닌지는 모른다.

점수 규칙: 면마다 모델의 원래 점수(raw)와 기준값(threshold)이 있고, 기록에는 `score = raw / threshold` 를 쓴다.
면마다 점수 크기가 달라도 같은 기준(1.0 이상이면 이상)으로 비교할 수 있게 하기 위해서다.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import numpy as np

from vision_inspection.domain.models import Result


class ModelError(Exception):
    """모델 폴더나 파일이 올바르지 않을 때. 메시지는 그대로 보여줄 수 있는 한국어 문장이다."""


@dataclass(frozen=True)
class FaceVerdict:
    """면 1장의 AI 판정."""

    face: int
    raw_score: float
    threshold: float

    @property
    def score(self) -> float:
        """기준값으로 나눈 점수. 1.0 이상이면 이상."""
        return self.raw_score / self.threshold

    @property
    def is_anomaly(self) -> bool:
        """이상(NG)으로 판단했는지."""
        return self.raw_score >= self.threshold

    @property
    def result(self) -> Result:
        """OK 또는 NG."""
        return Result.NG if self.is_anomaly else Result.OK


@dataclass(frozen=True)
class InferenceResult:
    """검사 1건(여러 면)의 AI 판정."""

    model_version: str
    verdicts: dict[int, FaceVerdict]  # 모델이 있는 면만 들어 있다

    @property
    def result(self) -> Result:
        """한 면이라도 이상이면 NG."""
        return Result.NG if any(v.is_anomaly for v in self.verdicts.values()) else Result.OK

    @property
    def score(self) -> float:
        """면별 점수 중 가장 큰 값. (판정에 가장 가까운 면)"""
        return max(v.score for v in self.verdicts.values())


class Inferencer(Protocol):
    """추론기 약속. 테스트에서는 가짜로 바꿔 끼운다."""

    model_version: str

    def predict(self, images: dict[int, np.ndarray]) -> InferenceResult:
        """면 번호별 이미지(BGR)를 판정한다. 모델이 없는 면은 건너뛴다. 실패하면 예외를 낸다."""
        ...
