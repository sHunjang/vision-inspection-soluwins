"""검사 기록의 데이터 모양. DB 표(inspections, images)와 1:1로 대응한다.

설계 근거: docs/design/db-schema.md, docs/design/modules.md 5장
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

NUM_FACES = 5  # 검사 대상의 면 수 (카메라 수와 같다)

# DB의 rel_path_is_relative 규칙과 같은 검사: 드라이브 문자나 슬래시로 시작하면 절대 경로,
# '..' 폴더가 들어 있으면 상위 폴더 탈출
_ABSOLUTE_PATH = re.compile(r"^([A-Za-z]:|[\\/])")
_PARENT_ESCAPE = re.compile(r"(^|[\\/])\.\.([\\/]|$)")


class Result(StrEnum):
    """판정 결과. 값은 DB에 저장되는 문자열과 같다."""

    OK = "OK"
    NG = "NG"


def validate_rel_path(rel_path: str) -> str:
    """이미지 상대 경로가 올바른지 검사하고, 올바르면 그대로 돌려준다.

    절대 경로나 상위 폴더 탈출(..)이면 ValueError를 낸다.
    """
    if not rel_path:
        raise ValueError("이미지 경로가 비어 있습니다")
    if _ABSOLUTE_PATH.match(rel_path):
        raise ValueError(f"절대 경로는 저장할 수 없습니다 (상대 경로여야 함): {rel_path}")
    if _PARENT_ESCAPE.search(rel_path):
        raise ValueError(f"상위 폴더('..')가 포함된 경로는 저장할 수 없습니다: {rel_path}")
    return rel_path


@dataclass(frozen=True)
class FaceImage:
    """면 1장의 이미지 정보. 파일 자체가 아니라 '어디에 저장했는가'만 담는다."""

    face: int
    rel_path: str
    captured_at: datetime
    ai_result: Result | None = None
    ai_score: float | None = None

    def __post_init__(self) -> None:
        """면 번호와 경로가 올바른지 만들 때 바로 검사한다."""
        if not 1 <= self.face <= NUM_FACES:
            raise ValueError(f"면 번호는 1~{NUM_FACES}이어야 합니다: {self.face}")
        validate_rel_path(self.rel_path)


@dataclass
class Inspection:
    """검사 1건. 촬영 시점에 만들고, 사람이 확정하면 confirm()으로 결과를 채운다."""

    product_id: str
    started_at: datetime
    inspection_id: uuid.UUID = field(default_factory=uuid.uuid4)
    faces: list[FaceImage] = field(default_factory=list)

    ai_result: Result | None = None
    ai_score: float | None = None
    ai_model: str | None = None

    human_result: Result | None = None
    defect_type: str | None = None
    reviewed_at: datetime | None = None
    note: str | None = None

    def __post_init__(self) -> None:
        """제품 ID가 비어 있지 않은지 검사한다."""
        if not self.product_id.strip():
            raise ValueError("제품 ID가 비어 있습니다")

    def add_face(self, image: FaceImage) -> None:
        """면 이미지를 추가한다. 같은 면이 이미 있으면 거부한다."""
        if any(f.face == image.face for f in self.faces):
            raise ValueError(f"면 {image.face}은 이미 등록되어 있습니다")
        self.faces.append(image)
        self.faces.sort(key=lambda f: f.face)

    def confirm(self, result: Result, reviewed_at: datetime, defect_type: str | None = None) -> None:
        """사람이 판정을 확정한다. NG이면 불량 유형이 반드시 있어야 한다. OK이면 유형은 지운다."""
        if result is Result.NG and not defect_type:
            raise ValueError("NG로 확정하려면 불량 유형이 필요합니다")
        self.human_result = result
        self.defect_type = defect_type if result is Result.NG else None
        self.reviewed_at = reviewed_at

    @property
    def is_confirmed(self) -> bool:
        """사람이 확정했는지 여부."""
        return self.human_result is not None
