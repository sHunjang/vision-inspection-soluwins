"""DB 저장 시험. 개발 PC의 로컬 PostgreSQL이 없으면 건너뛴다."""
from pathlib import Path

import psycopg
import pytest

from vision_inspection.config import load_config
from vision_inspection.db import RecordDb
from vision_inspection.records import read_record, write_record

CFG = Path(__file__).resolve().parents[1] / "configs" / "config.local.yaml"


@pytest.fixture
def db():
    if not CFG.exists() or "database" not in load_config(CFG):
        pytest.skip("config.local.yaml 에 database 설정이 없습니다")
    d = RecordDb(load_config(CFG)["database"])
    try:
        d.create_table()
    except psycopg.OperationalError:
        pytest.skip("DB에 연결할 수 없습니다")
    return d


def test_save_once_and_no_duplicate(db, tmp_path):
    write_record(tmp_path, "pytest제품", "NG", ["납땜 이상"], {})
    rec = read_record(tmp_path)
    assert db.save(tmp_path, rec) and db.save(tmp_path, rec)
    with db._connect() as conn:
        n = conn.execute(
            "SELECT count(*) FROM inspection_record WHERE folder=%s", (str(tmp_path),)
        ).fetchone()[0]
        conn.execute("DELETE FROM inspection_record WHERE folder=%s", (str(tmp_path),))
    assert n == 1


def test_save_fails_softly_when_server_unreachable(tmp_path):
    bad = RecordDb({"host": "127.0.0.1", "port": 1, "name": "x", "user": "x", "password": "x"})
    write_record(tmp_path, "p", "OK", [], {})
    assert bad.save(tmp_path, read_record(tmp_path)) is False
