"""검사 기록을 사내 PostgreSQL 서버에 저장한다. (사진은 파일로 두고 폴더 경로만 저장)"""
from __future__ import annotations

import json
import logging
from pathlib import Path

import psycopg

log = logging.getLogger(__name__)

CREATE_SQL = """
CREATE TABLE IF NOT EXISTS inspection_record (
    id             BIGSERIAL PRIMARY KEY,
    inspected_at   TIMESTAMP NOT NULL,
    product        TEXT NOT NULL,
    ai_result      TEXT,
    human_result   TEXT NOT NULL CHECK (human_result IN ('OK', 'NG')),
    defect_types   TEXT[] NOT NULL DEFAULT '{}',
    camera_errors  JSONB NOT NULL DEFAULT '{}',
    folder         TEXT NOT NULL UNIQUE
)
"""

INSERT_SQL = """
INSERT INTO inspection_record
    (inspected_at, product, ai_result, human_result, defect_types, camera_errors, folder)
VALUES (%s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (folder) DO NOTHING
"""


class RecordDb:
    """기록 저장용 DB. 연결 정보(host, port, name, user, password)는 설정 파일에서 받는다."""

    def __init__(self, cfg: dict) -> None:
        self.cfg = cfg

    def _connect(self) -> psycopg.Connection:
        c = self.cfg
        return psycopg.connect(
            host=c["host"], port=c.get("port", 5432), dbname=c["name"],
            user=c["user"], password=c["password"], connect_timeout=3,
        )

    def create_table(self) -> None:
        """기록 테이블이 없으면 만든다."""
        with self._connect() as conn:
            conn.execute(CREATE_SQL)

    def save(self, folder: Path, record: dict) -> bool:
        """기록 한 건을 저장한다. 같은 폴더는 한 번만 저장된다. 실패하면 False (로그를 남긴다)."""
        try:
            with self._connect() as conn:
                conn.execute(INSERT_SQL, (
                    record["time"], record["product"], record["ai_result"],
                    record["human_result"], record["defect_types"],
                    json.dumps(record["camera_errors"], ensure_ascii=False), str(folder),
                ))
            return True
        except Exception:
            log.exception("DB 저장 실패: %s", folder)
            return False
