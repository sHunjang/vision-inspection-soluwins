"""DB 스키마(001_init.sql, 002_roles.sql) 검증 테스트.

기존 PostgreSQL을 건드리지 않도록, 임시 폴더에 별도 PostgreSQL을 잠깐 띄워서 검사한다.
PostgreSQL 실행 파일(initdb 등)을 찾지 못하면 테스트를 건너뛴다.
"""

from __future__ import annotations

import glob
import shutil
import socket
import subprocess
import uuid
from datetime import UTC, datetime
from pathlib import Path

import psycopg
import pytest
from psycopg import errors

SQL_DIR = Path(__file__).resolve().parents[1] / "src" / "vision_inspection" / "storage" / "sql"


def _find_pg_bin() -> Path | None:
    """PostgreSQL 실행 파일 폴더를 찾는다. PATH, 기본 설치 위치 순서."""
    found = shutil.which("initdb")
    if found:
        return Path(found).parent
    candidates = sorted(glob.glob(r"C:\Program Files\PostgreSQL\*\bin\initdb.exe"), reverse=True)
    return Path(candidates[0]).parent if candidates else None


def _free_port() -> int:
    """비어 있는 포트 번호를 하나 얻는다."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def pg(tmp_path_factory):
    """임시 PostgreSQL을 띄우고 스키마를 적용한 뒤 접속 정보를 돌려준다. 끝나면 종료하고 지운다."""
    bin_dir = _find_pg_bin()
    if bin_dir is None:
        pytest.skip("PostgreSQL 실행 파일을 찾을 수 없어 건너뜁니다")

    data_dir = tmp_path_factory.mktemp("pgdata")
    port = _free_port()

    def exe(name: str) -> str:
        """실행 파일 이름으로 전체 경로를 만든다."""
        return str(bin_dir / name)

    subprocess.run(
        [exe("initdb"), "-D", str(data_dir), "-U", "postgres", "-A", "trust", "-E", "UTF8"],
        check=True, capture_output=True,
    )
    # 주의: 서버 프로세스가 출력 파이프를 계속 붙잡아 테스트가 멈추므로 capture_output 대신 DEVNULL을 쓴다
    subprocess.run(
        [exe("pg_ctl"), "start", "-D", str(data_dir), "-w", "-o", f"-p {port} -c listen_addresses=127.0.0.1",
         "-l", str(data_dir / "server.log")],
        check=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        def psql(*args: str) -> None:
            subprocess.run(
                [exe("psql"), "-h", "127.0.0.1", "-p", str(port), "-U", "postgres",
                 "-v", "ON_ERROR_STOP=1", *args],
                check=True, capture_output=True,
            )

        psql("-d", "postgres", "-c", "CREATE DATABASE vision")
        psql("-d", "vision", "-f", str(SQL_DIR / "001_init.sql"))
        psql("-d", "vision", "-v", "app_password='test-only-password'", "-f", str(SQL_DIR / "002_roles.sql"))
        yield {"host": "127.0.0.1", "port": port, "dbname": "vision"}
    finally:
        subprocess.run([exe("pg_ctl"), "stop", "-D", str(data_dir), "-m", "immediate"], capture_output=True, check=False)


@pytest.fixture
def admin(pg):
    """관리자 계정 연결 (자동 커밋)."""
    with psycopg.connect(**pg, user="postgres", autocommit=True) as conn:
        yield conn


@pytest.fixture
def app(pg):
    """프로그램 전용 계정(vision_app) 연결 (자동 커밋)."""
    with psycopg.connect(**pg, user="vision_app", autocommit=True) as conn:
        yield conn


NOW = datetime(2026, 12, 4, 9, 0, tzinfo=UTC)


def _insert_inspection(conn, **overrides) -> uuid.UUID:
    """검사 1건을 넣고 그 ID를 돌려준다."""
    values = {"inspection_id": uuid.uuid4(), "product_id": "P0001", "started_at": NOW,
              "human_result": None, "defect_type": None, "reviewed_at": None}
    values.update(overrides)
    conn.execute(
        """INSERT INTO inspections (inspection_id, product_id, started_at, human_result, defect_type, reviewed_at)
           VALUES (%(inspection_id)s, %(product_id)s, %(started_at)s, %(human_result)s, %(defect_type)s, %(reviewed_at)s)""",
        values,
    )
    return values["inspection_id"]


def test_schema_version_is_1(admin):
    """초기 구조의 버전이 1로 기록되어 있다."""
    assert admin.execute("SELECT max(version) FROM schema_version").fetchone()[0] == 1


def test_defect_types_seeded(admin):
    """임시 불량 유형이 들어 있다."""
    count = admin.execute("SELECT count(*) FROM defect_types WHERE active").fetchone()[0]
    assert count >= 1


def test_insert_inspection_with_images(app):
    """검사 1건과 5면 이미지를 정상적으로 넣을 수 있다."""
    iid = _insert_inspection(app)
    for face in range(1, 6):
        app.execute(
            "INSERT INTO images (inspection_id, face, rel_path, captured_at) VALUES (%s, %s, %s, %s)",
            (iid, face, f"2026-12-04/P0001/f{face}.jpg", NOW),
        )
    assert app.execute("SELECT count(*) FROM images WHERE inspection_id = %s", (iid,)).fetchone()[0] == 5


def test_ng_requires_defect_type(app):
    """사람이 NG로 확정하면 불량 유형이 없을 때 거부된다."""
    with pytest.raises(errors.CheckViolation):
        _insert_inspection(app, human_result="NG", reviewed_at=NOW)


def test_human_result_and_reviewed_at_together(app):
    """사람 판정만 있고 확정 시각이 없으면 거부된다."""
    with pytest.raises(errors.CheckViolation):
        _insert_inspection(app, human_result="OK")


def test_ng_with_defect_type_ok(app):
    """불량 유형과 함께 NG를 확정하면 들어간다."""
    _insert_inspection(app, human_result="NG", defect_type="solder", reviewed_at=NOW)


def test_unknown_defect_type_rejected(app):
    """목록에 없는 불량 유형은 거부된다."""
    with pytest.raises(errors.ForeignKeyViolation):
        _insert_inspection(app, human_result="NG", defect_type="없는유형", reviewed_at=NOW)


def test_face_out_of_range_rejected(app):
    """면 번호는 1~5만 허용된다."""
    iid = _insert_inspection(app)
    with pytest.raises(errors.CheckViolation):
        app.execute(
            "INSERT INTO images (inspection_id, face, rel_path, captured_at) VALUES (%s, 6, 'a/b.jpg', %s)",
            (iid, NOW),
        )


def test_duplicate_face_rejected(app):
    """같은 검사의 같은 면은 두 번 들어갈 수 없다."""
    iid = _insert_inspection(app)
    sql = "INSERT INTO images (inspection_id, face, rel_path, captured_at) VALUES (%s, 1, 'a/b.jpg', %s)"
    app.execute(sql, (iid, NOW))
    with pytest.raises(errors.UniqueViolation):
        app.execute(sql, (iid, NOW))


@pytest.mark.parametrize("bad_path", ["C:\\data\\a.jpg", "D:/data/a.jpg", "/etc/a.jpg", "\\\\server\\a.jpg",
                                      "..\\a.jpg", "x/../../a.jpg"])
def test_absolute_or_escaping_path_rejected(app, bad_path):
    """절대 경로와 상위 폴더 탈출 경로는 거부된다."""
    iid = _insert_inspection(app)
    with pytest.raises(errors.CheckViolation):
        app.execute(
            "INSERT INTO images (inspection_id, face, rel_path, captured_at) VALUES (%s, 1, %s, %s)",
            (iid, bad_path, NOW),
        )


def test_idempotent_upsert(app):
    """같은 검사 ID를 두 번 보내도 한 건만 남고, 두 번째 전송의 사람 판정이 반영된다. (재전송 안전성)"""
    iid = uuid.uuid4()
    insert = """
        INSERT INTO inspections (inspection_id, product_id, started_at, human_result, reviewed_at)
        VALUES (%(id)s, 'P9', %(t)s, %(r)s, %(rt)s)
        ON CONFLICT (inspection_id) DO UPDATE
           SET human_result = EXCLUDED.human_result,
               reviewed_at  = EXCLUDED.reviewed_at,
               updated_at   = now()"""
    app.execute(insert, {"id": iid, "t": NOW, "r": None, "rt": None})
    app.execute(insert, {"id": iid, "t": NOW, "r": None, "rt": None})   # 재전송: 변화 없음
    app.execute(insert, {"id": iid, "t": NOW, "r": "OK", "rt": NOW})    # 사람 판정 갱신
    rows = app.execute("SELECT human_result FROM inspections WHERE inspection_id = %s", (iid,)).fetchall()
    assert rows == [("OK",)]


def test_app_role_cannot_delete_or_drop(app):
    """프로그램 계정은 삭제와 구조 변경을 할 수 없다."""
    iid = _insert_inspection(app)
    with pytest.raises(errors.InsufficientPrivilege):
        app.execute("DELETE FROM inspections WHERE inspection_id = %s", (iid,))
    with pytest.raises(errors.InsufficientPrivilege):
        app.execute("DROP TABLE images")
    with pytest.raises(errors.InsufficientPrivilege):
        app.execute("INSERT INTO defect_types (code, name_ko) VALUES ('x', 'x')")
