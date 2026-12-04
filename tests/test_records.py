"""storage/records.py 테스트: 검사 기록 <-> JSON 문서 변환."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime

import pytest
from fakes import NOW, make_inspection

from vision_inspection.domain.models import Inspection, Result
from vision_inspection.storage.records import (
    RecordError,
    inspection_from_record,
    inspection_to_record,
)


def test_roundtrip_full_inspection():
    """사람 판정과 5면 이미지까지 JSON 을 거쳐도 똑같이 복원된다."""
    insp = make_inspection(ai_result=Result.NG, ai_score=0.87, ai_model="m1", note="메모")
    insp.confirm(Result.NG, NOW, defect_type="solder")
    record = json.loads(json.dumps(inspection_to_record(insp), ensure_ascii=False))
    restored = inspection_from_record(record)
    assert restored == insp


def test_roundtrip_minimal_inspection():
    """사람 판정이 없고 이미지도 없는 최소 기록도 복원된다."""
    insp = Inspection(product_id="P1", started_at=NOW)
    assert inspection_from_record(inspection_to_record(insp)) == insp


def test_naive_datetime_rejected():
    """시간대 없는 시각은 모호하므로 기록을 만드는 단계에서 거부한다."""
    insp = Inspection(product_id="P1", started_at=datetime(2026, 12, 4, 9, 0))
    with pytest.raises(RecordError, match="시간대"):
        inspection_to_record(insp)


def test_timezone_preserved():
    """시간대가 있는 시각은 같은 순간으로 복원된다."""
    insp = Inspection(product_id="P1", started_at=datetime(2026, 12, 4, 18, 0, tzinfo=UTC))
    assert inspection_from_record(inspection_to_record(insp)).started_at == insp.started_at


def _good() -> dict:
    """정상 기록 딕셔너리."""
    return inspection_to_record(make_inspection())


@pytest.mark.parametrize(
    "mutate,message",
    [
        (lambda r: r.update(kind="other"), "종류"),
        (lambda r: r.update(version=99), "버전"),
        (lambda r: r.pop("product_id"), "잘못"),
        (lambda r: r.update(inspection_id="not-a-uuid"), "잘못"),
        (lambda r: r.update(started_at="2026-12-04T09:00:00"), "시간대"),
        (lambda r: r.update(started_at="어제"), "형식"),
        (lambda r: r.update(started_at=None), "비어"),
        (lambda r: r.update(human_result="MAYBE"), "human_result"),
        (lambda r: r.update(product_id=" "), "제품 ID"),
        (lambda r: r["faces"][0].update(face=9), "면 번호"),
        (lambda r: r["faces"][0].update(rel_path="C:\\a.jpg"), "절대 경로"),
        (lambda r: r["faces"].append(dict(r["faces"][0])), "이미 등록"),
    ],
)
def test_invalid_records_rejected(mutate, message):
    """깨지거나 규칙에 어긋난 기록은 RecordError 로 거부된다. (예외 종류가 하나로 모여 호출하는 쪽이 다루기 쉽다)"""
    record = _good()
    mutate(record)
    with pytest.raises(RecordError, match=message):
        inspection_from_record(record)


@pytest.mark.parametrize("bad", [None, [], "text", 42])
def test_non_dict_rejected(bad):
    """객체 형식이 아니면 거부된다."""
    with pytest.raises(RecordError):
        inspection_from_record(bad)


def test_uuid_roundtrip():
    """검사 ID 가 그대로 유지된다. (재전송 중복 방지의 열쇠)"""
    iid = uuid.uuid4()
    insp = make_inspection(inspection_id=iid)
    assert inspection_from_record(inspection_to_record(insp)).inspection_id == iid
