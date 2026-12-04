"""이력 조회에 쓰는 데이터 모양. (화면 B: docs/design/ui-wireframe.md 3장)"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from vision_inspection.domain.models import Result

UNCONFIRMED = "UNCONFIRMED"  # 결과 필터에서 '사람이 아직 확정하지 않은 것'을 뜻하는 값
MAX_ROWS = 500  # 한 번에 가져오는 최대 행 수. 더 있으면 기간이나 조건을 좁히게 한다.


class HistoryError(Exception):
    """이력 조회, 수정 실패. 메시지는 작업자에게 그대로 보여줄 수 있는 한국어 문장이다."""


@dataclass(frozen=True)
class HistoryFilter:
    """이력 조회 조건. 기간은 PC의 현지 날짜 기준이고 양 끝을 포함한다."""

    date_from: date
    date_to: date
    product_id: str = ""  # 비우면 전체. 입력하면 포함 검색
    result: str = ""  # "", "OK", "NG", UNCONFIRMED


@dataclass(frozen=True)
class HistoryRow:
    """목록의 한 줄(검사 1건)."""

    inspection_id: str
    product_id: str
    started_at: datetime
    ai_result: Result | None
    human_result: Result | None
    defect_type: str | None  # 코드
    defect_name: str | None  # 화면에 보일 이름
    note: str | None
    face_count: int

    @property
    def is_confirmed(self) -> bool:
        """사람이 확정했는지."""
        return self.human_result is not None
