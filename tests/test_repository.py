"""storage/repository.py 테스트: 임시 PostgreSQL 에 실제로 쓰고 읽어서 확인한다."""

from __future__ import annotations

import socket
import time
import uuid

import psycopg
import pytest
from conftest import APP_PASSWORD, APP_USER
from fakes import NOW, make_inspection

from vision_inspection.config import DatabaseConfig
from vision_inspection.domain.models import Result
from vision_inspection.storage.repository import (
    PermanentDbError,
    PostgresRepository,
    TransientDbError,
)


@pytest.fixture
def repo(pg):
    """임시 DB 에 연결하는 저장소. 테스트가 끝나면 연결을 닫는다."""
    cfg = DatabaseConfig(
        host=pg["host"], port=pg["port"], name=pg["dbname"], user=APP_USER, password=APP_PASSWORD, sslmode="disable"
    )
    repository = PostgresRepository(cfg)
    yield repository
    repository.close()


@pytest.fixture
def admin(pg):
    """내용을 직접 확인하기 위한 관리자 연결."""
    with psycopg.connect(**pg, user="postgres", autocommit=True) as conn:
        yield conn


def _row(admin, iid):
    """검사 1건의 (사람 판정, 불량 유형, 확정 시각 있음 여부, 메모)를 읽는다."""
    return admin.execute(
        "SELECT human_result, defect_type, reviewed_at IS NOT NULL, note FROM inspections WHERE inspection_id = %s", (iid,)
    ).fetchone()


def _count(admin, table, iid):
    """검사 ID 에 해당하는 행 수."""
    return admin.execute(f"SELECT count(*) FROM {table} WHERE inspection_id = %s", (iid,)).fetchone()[0]


def test_save_new_inspection(repo, admin):
    """검사 1건과 5면 이미지가 저장된다."""
    insp = make_inspection()
    repo.upsert_inspection(insp)
    assert _count(admin, "inspections", insp.inspection_id) == 1
    assert _count(admin, "images", insp.inspection_id) == 5
    paths = admin.execute("SELECT rel_path FROM images WHERE inspection_id = %s ORDER BY face", (insp.inspection_id,)).fetchall()
    assert [p[0] for p in paths] == [f.rel_path for f in insp.faces]


def test_resend_is_idempotent(repo, admin):
    """같은 기록을 여러 번 보내도 한 건만 남는다. (재전송 안전성)"""
    insp = make_inspection()
    for _ in range(3):
        repo.upsert_inspection(insp)
    assert _count(admin, "inspections", insp.inspection_id) == 1
    assert _count(admin, "images", insp.inspection_id) == 5


def test_human_review_update(repo, admin):
    """촬영 직후 기록을 보낸 뒤 사람 판정을 확정해서 다시 보내면 판정이 반영된다."""
    insp = make_inspection()
    repo.upsert_inspection(insp)
    assert _row(admin, insp.inspection_id)[:3] == (None, None, False)

    insp.confirm(Result.NG, NOW, defect_type="solder")
    repo.upsert_inspection(insp)
    assert _row(admin, insp.inspection_id)[:3] == ("NG", "solder", True)
    assert _count(admin, "images", insp.inspection_id) == 5


def test_late_capture_record_does_not_erase_review(repo, admin):
    """뒤늦게 다시 도착한 '촬영 직후 기록'이 이미 확정된 사람 판정을 지우지 않는다."""
    insp = make_inspection()
    capture_snapshot = make_inspection(inspection_id=insp.inspection_id)  # 사람 판정 없는 같은 검사
    insp.confirm(Result.NG, NOW, defect_type="solder")
    repo.upsert_inspection(insp)
    repo.upsert_inspection(capture_snapshot)
    assert _row(admin, insp.inspection_id)[:3] == ("NG", "solder", True)


def test_correction_ng_to_ok_clears_defect_type(repo, admin):
    """NG 를 OK 로 고치면 불량 유형이 함께 지워진다. (OK 인데 유형이 남는 모순 방지)"""
    insp = make_inspection()
    insp.confirm(Result.NG, NOW, defect_type="solder")
    repo.upsert_inspection(insp)
    insp.confirm(Result.OK, NOW)
    repo.upsert_inspection(insp)
    assert _row(admin, insp.inspection_id)[:3] == ("OK", None, True)


def test_note_kept_when_later_record_has_none(repo, admin):
    """메모는 새 기록에 값이 있을 때만 바뀐다."""
    insp = make_inspection(note="처음 메모")
    repo.upsert_inspection(insp)
    repo.upsert_inspection(make_inspection(inspection_id=insp.inspection_id))
    assert _row(admin, insp.inspection_id)[3] == "처음 메모"


def test_unknown_defect_type_is_permanent_and_rolled_back(repo, admin):
    """목록에 없는 불량 유형은 영구 오류이고, 아무것도 저장되지 않는다."""
    insp = make_inspection()
    insp.confirm(Result.NG, NOW, defect_type="없는유형")
    with pytest.raises(PermanentDbError):
        repo.upsert_inspection(insp)
    assert _count(admin, "inspections", insp.inspection_id) == 0
    assert _count(admin, "images", insp.inspection_id) == 0


def test_repository_works_after_permanent_error(repo, admin):
    """영구 오류 뒤에도 같은 저장소로 다음 기록을 저장할 수 있다."""
    bad = make_inspection()
    bad.confirm(Result.NG, NOW, defect_type="없는유형")
    with pytest.raises(PermanentDbError):
        repo.upsert_inspection(bad)
    good = make_inspection()
    repo.upsert_inspection(good)
    assert _count(admin, "inspections", good.inspection_id) == 1


def test_connection_refused_is_transient():
    """DB 에 연결할 수 없으면 일시적 오류다. (나중에 다시 시도하면 된다)"""
    with socket.socket() as s:  # 아무도 듣지 않는 포트를 얻는다
        s.bind(("127.0.0.1", 0))
        closed_port = s.getsockname()[1]
    cfg = DatabaseConfig(host="127.0.0.1", port=closed_port, name="vision", user="x", password="x", sslmode="disable")
    repository = PostgresRepository(cfg)
    with pytest.raises(TransientDbError):
        repository.upsert_inspection(make_inspection())


def test_reconnects_after_connection_killed(repo, admin):
    """서버가 연결을 끊어도(DB 재시작, 네트워크 단절 등) 일시적 오류 뒤 다음 호출에서 다시 연결해 저장한다."""
    first = make_inspection()
    repo.upsert_inspection(first)

    admin.execute(
        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE usename = %s AND pid <> pg_backend_pid()", (APP_USER,)
    )
    time.sleep(0.3)

    second = make_inspection()
    with pytest.raises(TransientDbError):
        repo.upsert_inspection(second)
    repo.upsert_inspection(second)  # 두 번째 시도는 새로 연결해서 성공
    assert _count(admin, "inspections", second.inspection_id) == 1


def test_uuid_type_roundtrip(repo, admin):
    """검사 ID 가 DB 의 uuid 형식으로 저장된다."""
    insp = make_inspection()
    repo.upsert_inspection(insp)
    stored = admin.execute("SELECT inspection_id FROM inspections WHERE inspection_id = %s", (insp.inspection_id,)).fetchone()[0]
    assert isinstance(stored, uuid.UUID)
