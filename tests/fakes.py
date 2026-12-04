"""테스트에서 실제 부품 대신 끼워 쓰는 가짜들과 도우미."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from vision_inspection.domain.models import FaceImage, Inspection

NOW = datetime(2026, 12, 4, 9, 0, tzinfo=UTC)


def make_inspection(product_id: str = "P0001", faces: int = 5, **kwargs) -> Inspection:
    """면 이미지가 채워진 테스트용 검사 1건을 만든다."""
    insp = Inspection(product_id=product_id, started_at=NOW, inspection_id=kwargs.pop("inspection_id", uuid.uuid4()), **kwargs)
    for n in range(1, faces + 1):
        insp.add_face(FaceImage(face=n, rel_path=f"2026-12-04/{product_id}/{insp.inspection_id.hex[:8]}/f{n}.jpg", captured_at=NOW))
    return insp


class FakeRepository:
    """DB 대신 메모리에 모으는 가짜 저장소. 미리 정해 둔 순서대로 일부러 실패시킬 수 있다."""

    def __init__(self) -> None:
        """보낸 기록과 실패 계획을 비워서 시작한다."""
        self.sent: list[Inspection] = []
        self.calls = 0
        self._script: list[Exception] = []

    def fail_with(self, exc: Exception, times: int = 1) -> None:
        """앞으로 times 번의 호출을 exc 로 실패시킨다."""
        self._script.extend([exc] * times)

    def fail_forever(self, exc: Exception) -> None:
        """이후 모든 호출을 실패시킨다."""
        self._script = [exc] * 100_000

    def upsert_inspection(self, inspection: Inspection) -> None:
        """계획에 따라 실패하거나, 성공하면 보낸 목록에 추가한다."""
        self.calls += 1
        if self._script:
            raise self._script.pop(0)
        self.sent.append(inspection)
