"""USB 내보내기에 쓰는 데이터 모양. (설계: docs/design/overview.md 6장)"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


class UsbError(Exception):
    """USB 작업을 시작할 수 없거나 중간에 멈춘 이유. 메시지는 작업자에게 그대로 보여줄 수 있는 한국어 문장이다."""


@dataclass(frozen=True)
class ExportRow:
    """운반(B)용 목록의 한 줄: 이미지 1장과 그 검사의 라벨."""

    inspection_id: str
    product_id: str
    started_at: datetime
    face: int
    rel_path: str
    human_result: str  # "OK", "NG", 확정 전이면 ""
    defect_type: str
    ai_result: str
    note: str


@dataclass
class UsbResult:
    """USB 작업 결과 요약."""

    action: str  # "백업" 또는 "내보내기"
    copied: int = 0
    skipped: int = 0  # 이미 같은 파일이 있어서 건너뜀
    failed: int = 0
    total_bytes: int = 0
    cancelled: bool = False
    warnings: list[str] = field(default_factory=list)  # 일부만 실패했거나 건너뛴 기능이 있을 때의 설명

    @property
    def ok(self) -> bool:
        """실패 없이 끝났는지. (취소도 성공이 아니다)"""
        return self.failed == 0 and not self.cancelled

    def summary(self) -> str:
        """한 줄 요약. 상태 화면에 보여준다."""
        if self.cancelled:
            head = f"{self.action} 중단"
        else:
            head = f"{self.action} {'완료' if self.ok else '일부 실패'}"
        text = f"{head}: 복사 {self.copied}장, 건너뜀 {self.skipped}장"
        if self.failed:
            text += f", 실패 {self.failed}장"
        if self.total_bytes:
            text += f", {self.total_bytes / 1024 / 1024:,.0f} MB"
        return text
