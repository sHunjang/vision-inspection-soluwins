"""domain/models.py 테스트: 면 이미지, 검사, 판정 확정 규칙."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest

from vision_inspection.domain.models import (
    FaceImage,
    Inspection,
    Result,
    validate_rel_path,
)

NOW = datetime(2026, 12, 4, 9, 0, tzinfo=UTC)


def _inspection() -> Inspection:
    """테스트용 검사 1건."""
    return Inspection(product_id="P0001", started_at=NOW)


@pytest.mark.parametrize("path", ["2026-12-04/P0001/f1.jpg", "a\\b\\c.jpg", "f1.jpg", "a..b/c.jpg"])
def test_valid_rel_paths(path):
    """정상적인 상대 경로는 통과한다. (a..b 처럼 이름 안의 점 두 개는 허용)"""
    assert validate_rel_path(path) == path


@pytest.mark.parametrize("path", ["", "C:\\a.jpg", "d:/a.jpg", "/a.jpg", "\\\\server\\a.jpg", "..\\a.jpg", "a/../b.jpg", "a/.."])
def test_invalid_rel_paths(path):
    """빈 경로, 절대 경로, 상위 폴더 탈출은 거부된다."""
    with pytest.raises(ValueError):
        validate_rel_path(path)


@pytest.mark.parametrize("face", [0, 6, -1])
def test_face_number_out_of_range(face):
    """면 번호는 1~5만 허용된다."""
    with pytest.raises(ValueError):
        FaceImage(face=face, rel_path="a.jpg", captured_at=NOW)


def test_face_image_rejects_absolute_path():
    """FaceImage 는 만들 때 경로를 검사한다."""
    with pytest.raises(ValueError):
        FaceImage(face=1, rel_path="C:\\a.jpg", captured_at=NOW)


def test_inspection_gets_unique_id():
    """검사 ID 는 자동으로 만들어지고 매번 다르다."""
    a, b = _inspection(), _inspection()
    assert isinstance(a.inspection_id, uuid.UUID)
    assert a.inspection_id != b.inspection_id


def test_empty_product_id_rejected():
    """제품 ID 가 공백뿐이면 거부된다."""
    with pytest.raises(ValueError):
        Inspection(product_id="  ", started_at=NOW)


def test_add_face_sorted_and_no_duplicates():
    """면은 번호 순으로 정렬되고, 같은 면은 두 번 넣을 수 없다."""
    insp = _inspection()
    insp.add_face(FaceImage(face=3, rel_path="f3.jpg", captured_at=NOW))
    insp.add_face(FaceImage(face=1, rel_path="f1.jpg", captured_at=NOW))
    assert [f.face for f in insp.faces] == [1, 3]
    with pytest.raises(ValueError):
        insp.add_face(FaceImage(face=1, rel_path="other.jpg", captured_at=NOW))


def test_confirm_ng_requires_defect_type():
    """NG 확정에는 불량 유형이 필요하고, 실패해도 상태는 바뀌지 않는다."""
    insp = _inspection()
    with pytest.raises(ValueError):
        insp.confirm(Result.NG, NOW)
    assert not insp.is_confirmed


def test_confirm_ng_and_ok():
    """NG 는 유형을 저장하고, OK 로 바꾸면 유형을 지운다."""
    insp = _inspection()
    insp.confirm(Result.NG, NOW, defect_type="solder")
    assert insp.is_confirmed
    assert insp.defect_type == "solder"
    insp.confirm(Result.OK, NOW, defect_type="solder")
    assert insp.human_result is Result.OK
    assert insp.defect_type is None


def test_result_values_match_db():
    """Result 의 값은 DB 에 저장되는 문자열(OK/NG)과 같다."""
    assert Result.OK == "OK"
    assert Result("NG") is Result.NG
