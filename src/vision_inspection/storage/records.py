"""검사 기록(Inspection)을 JSON 문서로 바꾸고 되돌린다. 재전송 대기열 파일의 내용이 된다.

주의: 시각은 반드시 시간대(tz)가 있어야 한다. 시간대 없는 시각은 DB가 어느 나라 시간으로 해석할지 모호해서 거부한다.
설계 근거: docs/design/overview.md 5장
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from vision_inspection.domain.models import FaceImage, Inspection, Result

RECORD_KIND = "inspection_upsert"
RECORD_VERSION = 1


class RecordError(ValueError):
    """대기열 문서의 형식이 잘못되었을 때 발생한다. 재시도해도 소용없는 오류다."""


def _dt_to_text(value: datetime | None, name: str) -> str | None:
    """시각을 문자열로 바꾼다. 시간대가 없으면 거부한다."""
    if value is None:
        return None
    if value.tzinfo is None:
        raise RecordError(f"'{name}' 시각에 시간대(tz)가 없습니다. 시간대가 있는 시각을 써야 합니다")
    return value.isoformat()


def _dt_from_text(value: Any, name: str) -> datetime | None:
    """문자열을 시각으로 되돌린다. 시간대가 없으면 거부한다."""
    if value is None:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise RecordError(f"'{name}' 시각 형식이 잘못되었습니다: {value!r}") from exc
    if parsed.tzinfo is None:
        raise RecordError(f"'{name}' 시각에 시간대(tz)가 없습니다")
    return parsed


def _result_from_text(value: Any, name: str) -> Result | None:
    """'OK'/'NG' 문자열을 Result 로 바꾼다."""
    if value is None:
        return None
    try:
        return Result(value)
    except ValueError as exc:
        raise RecordError(f"'{name}' 값이 잘못되었습니다: {value!r}") from exc


def inspection_to_record(inspection: Inspection) -> dict[str, Any]:
    """검사 기록을 JSON 으로 저장할 수 있는 딕셔너리로 만든다."""
    return {
        "kind": RECORD_KIND,
        "version": RECORD_VERSION,
        "inspection_id": str(inspection.inspection_id),
        "product_id": inspection.product_id,
        "started_at": _dt_to_text(inspection.started_at, "started_at"),
        "ai_result": inspection.ai_result.value if inspection.ai_result else None,
        "ai_score": inspection.ai_score,
        "ai_model": inspection.ai_model,
        "human_result": inspection.human_result.value if inspection.human_result else None,
        "defect_type": inspection.defect_type,
        "reviewed_at": _dt_to_text(inspection.reviewed_at, "reviewed_at"),
        "note": inspection.note,
        "faces": [
            {
                "face": f.face,
                "rel_path": f.rel_path,
                "captured_at": _dt_to_text(f.captured_at, "captured_at"),
                "ai_result": f.ai_result.value if f.ai_result else None,
                "ai_score": f.ai_score,
            }
            for f in inspection.faces
        ],
    }


def inspection_from_record(record: Any) -> Inspection:
    """딕셔너리에서 검사 기록을 복원한다. 형식이 잘못되었으면 RecordError."""
    if not isinstance(record, dict):
        raise RecordError("기록이 객체(딕셔너리) 형식이 아닙니다")
    if record.get("kind") != RECORD_KIND:
        raise RecordError(f"알 수 없는 기록 종류입니다: {record.get('kind')!r}")
    if record.get("version") != RECORD_VERSION:
        raise RecordError(f"지원하지 않는 기록 버전입니다: {record.get('version')!r}")

    try:
        inspection = Inspection(
            product_id=record["product_id"],
            started_at=_dt_from_text(record["started_at"], "started_at"),
            inspection_id=uuid.UUID(record["inspection_id"]),
            ai_result=_result_from_text(record.get("ai_result"), "ai_result"),
            ai_score=record.get("ai_score"),
            ai_model=record.get("ai_model"),
            human_result=_result_from_text(record.get("human_result"), "human_result"),
            defect_type=record.get("defect_type"),
            reviewed_at=_dt_from_text(record.get("reviewed_at"), "reviewed_at"),
            note=record.get("note"),
        )
        if inspection.started_at is None:
            raise RecordError("'started_at' 이 비어 있습니다")
        for item in record.get("faces", []):
            inspection.add_face(
                FaceImage(
                    face=item["face"],
                    rel_path=item["rel_path"],
                    captured_at=_dt_from_text(item["captured_at"], "captured_at"),
                    ai_result=_result_from_text(item.get("ai_result"), "face.ai_result"),
                    ai_score=item.get("ai_score"),
                )
            )
    except RecordError:
        raise
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise RecordError(f"기록 내용이 잘못되었습니다: {exc}") from exc
    return inspection
