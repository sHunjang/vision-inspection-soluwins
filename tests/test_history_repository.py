"""storage/history_repository.py 테스트: 임시 PostgreSQL 에 기록을 넣고 조회, 수정한다."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from conftest import APP_PASSWORD, APP_USER
from fakes import NOW, make_inspection

from vision_inspection.config import DatabaseConfig
from vision_inspection.domain.history import UNCONFIRMED, HistoryError, HistoryFilter
from vision_inspection.domain.models import Result
from vision_inspection.storage.history_repository import PostgresHistory, _escape_like
from vision_inspection.storage.repository import PostgresRepository

DAY = NOW.astimezone().date()


@pytest.fixture
def db(pg):
    """(쓰기 저장소, 이력 저장소). 테스트마다 서로 다른 제품 ID 를 써서 다른 테스트의 기록과 섞이지 않게 한다."""
    cfg = DatabaseConfig(
        host=pg["host"], port=pg["port"], name=pg["dbname"], user=APP_USER, password=APP_PASSWORD, sslmode="disable"
    )
    writer, history = PostgresRepository(cfg), PostgresHistory(cfg)
    yield writer, history
    writer.close()
    history.close()


def _confirmed(product: str, result: Result, defect: str | None = None):
    """사람이 확정한 검사."""
    insp = make_inspection(product)
    insp.confirm(result, NOW, defect)
    return insp


def _find(history, product: str, **kwargs):
    """제품 ID 로 조회한 결과."""
    return history.search(HistoryFilter(DAY, DAY, product_id=product, **kwargs))


def test_조회는_제품_ID로_찾고_면_수를_센다(db):
    writer, history = db
    writer.upsert_inspection(_confirmed("HIST-A-1", Result.OK))
    rows = _find(history, "HIST-A-1")
    assert len(rows) == 1
    assert rows[0].human_result is Result.OK and rows[0].face_count == 5 and rows[0].defect_name is None


def test_NG_행은_불량_유형_이름을_함께_돌려준다(db):
    writer, history = db
    writer.upsert_inspection(_confirmed("HIST-B-1", Result.NG, "solder"))
    row = _find(history, "HIST-B-1")[0]
    assert row.defect_type == "solder" and row.defect_name == "납땜 불량"


def test_결과_필터는_미확정과_OK_NG를_가른다(db):
    writer, history = db
    writer.upsert_inspection(_confirmed("HIST-C-ok", Result.OK))
    writer.upsert_inspection(_confirmed("HIST-C-ng", Result.NG, "other"))
    writer.upsert_inspection(make_inspection("HIST-C-none"))
    assert {r.product_id for r in _find(history, "HIST-C", result="OK")} == {"HIST-C-ok"}
    assert {r.product_id for r in _find(history, "HIST-C", result="NG")} == {"HIST-C-ng"}
    assert {r.product_id for r in _find(history, "HIST-C", result=UNCONFIRMED)} == {"HIST-C-none"}
    assert len(_find(history, "HIST-C")) == 3


def test_기간_밖의_검사는_나오지_않는다(db):
    writer, history = db
    writer.upsert_inspection(_confirmed("HIST-D-1", Result.OK))
    other = DAY + timedelta(days=3)
    assert history.search(HistoryFilter(other, other, product_id="HIST-D-1")) == []


def test_제품_ID의_퍼센트와_밑줄은_글자로_검색한다(db):
    writer, history = db
    writer.upsert_inspection(_confirmed("HIST-E_1", Result.OK))
    writer.upsert_inspection(_confirmed("HIST-EX1", Result.OK))
    assert [r.product_id for r in _find(history, "E_1")] == ["HIST-E_1"]
    assert _find(history, "%") == []
    assert _escape_like("a%b_c\\") == "a\\%b\\_c\\\\"


def test_면_경로를_면_번호별로_돌려준다(db):
    writer, history = db
    insp = make_inspection("HIST-F-1")
    writer.upsert_inspection(insp)
    paths = history.face_paths(str(insp.inspection_id))
    assert sorted(paths) == [1, 2, 3, 4, 5]
    assert paths[3].endswith("/f3.jpg")


def test_불량_유형_목록은_사용중인_것만(db):
    _, history = db
    types = dict(history.defect_types())
    assert types["solder"] == "납땜 불량" and len(types) >= 5


def test_판정_수정은_사람_판정을_바꾸고_OK로_바꾸면_유형이_지워진다(db):
    writer, history = db
    insp = _confirmed("HIST-G-1", Result.NG, "solder")
    writer.upsert_inspection(insp)
    history.update_review(str(insp.inspection_id), Result.OK, "solder", " 재확인 ")
    row = _find(history, "HIST-G-1")[0]
    assert row.human_result is Result.OK and row.defect_type is None and row.note == "재확인"


def test_미확정_검사도_이력에서_확정할_수_있다(db):
    writer, history = db
    insp = make_inspection("HIST-H-1")
    writer.upsert_inspection(insp)
    history.update_review(str(insp.inspection_id), Result.NG, "other", None)
    row = _find(history, "HIST-H-1")[0]
    assert row.human_result is Result.NG and row.defect_type == "other"


def test_NG에_유형이_없으면_DB에_가기_전에_거부한다(db):
    _, history = db
    with pytest.raises(HistoryError, match="불량 유형"):
        history.update_review(str(uuid.uuid4()), Result.NG, None, None)


def test_없는_검사를_수정하면_찾지_못했다고_알린다(db):
    _, history = db
    with pytest.raises(HistoryError, match="찾지 못했습니다"):
        history.update_review(str(uuid.uuid4()), Result.OK, None, None)


def test_없는_불량_유형은_규칙_위반으로_알린다(db):
    writer, history = db
    insp = make_inspection("HIST-I-1")
    writer.upsert_inspection(insp)
    with pytest.raises(HistoryError, match="DB 규칙"):
        history.update_review(str(insp.inspection_id), Result.NG, "no_such_type", None)


def test_DB에_연결할_수_없으면_한국어_오류가_난다():
    cfg = DatabaseConfig(host="127.0.0.1", port=1, name="x", user="x", password="x", sslmode="disable")
    history = PostgresHistory(cfg)
    with pytest.raises(HistoryError, match="연결 상태"):
        history.search(HistoryFilter(DAY, DAY))


def test_내보내기_행은_이미지_1장당_한_줄이고_확정된_검사만_기본이다(db):
    writer, history = db
    writer.upsert_inspection(_confirmed("EXP-A-ok", Result.OK))
    writer.upsert_inspection(_confirmed("EXP-A-ng", Result.NG, "solder"))
    writer.upsert_inspection(make_inspection("EXP-A-none"))
    rows = [r for r in history.export_rows(DAY, DAY) if r.product_id.startswith("EXP-A")]
    assert len(rows) == 10 and {r.product_id for r in rows} == {"EXP-A-ok", "EXP-A-ng"}
    ng = next(r for r in rows if r.product_id == "EXP-A-ng")
    assert ng.human_result == "NG" and ng.defect_type == "solder" and ng.rel_path.endswith(f"/f{ng.face}.jpg")
    all_rows = [r for r in history.export_rows(DAY, DAY, confirmed_only=False) if r.product_id.startswith("EXP-A")]
    assert len(all_rows) == 15
