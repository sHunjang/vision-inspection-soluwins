"""PostgreSQL 에서 검사 이력을 읽고, 사람 판정을 고친다. SQL 은 이 파일과 repository.py 에만 둔다.

쓰기용 PostgresRepository 와 연결을 따로 쓴다. (조회가 느려도 재전송 스레드를 막지 않게)
오류는 모두 HistoryError(한국어 메시지)로 바꿔서 화면이 그대로 보여줄 수 있게 한다.
"""

from __future__ import annotations

import logging
import threading
from datetime import date, datetime, time, timedelta

import psycopg

from vision_inspection.config import DatabaseConfig
from vision_inspection.domain.history import (
    MAX_ROWS,
    UNCONFIRMED,
    HistoryError,
    HistoryFilter,
    HistoryRow,
)
from vision_inspection.domain.models import Result
from vision_inspection.domain.usb import ExportRow
from vision_inspection.storage.repository import CONNECT_TIMEOUT_SECONDS

logger = logging.getLogger(__name__)

_SEARCH = """
SELECT i.inspection_id::text, i.product_id, i.started_at, i.ai_result, i.human_result,
       i.defect_type, d.name_ko, i.note,
       (SELECT count(*) FROM images m WHERE m.inspection_id = i.inspection_id) AS face_count
FROM inspections i
LEFT JOIN defect_types d ON d.code = i.defect_type
WHERE i.started_at >= %(start)s AND i.started_at < %(end)s
  AND (%(product)s = '' OR i.product_id ILIKE %(product_like)s)
  AND (%(result)s = ''
       OR (%(result)s = 'UNCONFIRMED' AND i.human_result IS NULL)
       OR i.human_result = %(result)s)
ORDER BY i.started_at DESC
LIMIT %(limit)s
"""

_FACES = "SELECT face, rel_path FROM images WHERE inspection_id = %s ORDER BY face"

_UPDATE_REVIEW = """
UPDATE inspections
SET human_result = %(result)s, defect_type = %(defect)s, reviewed_at = now(),
    note = %(note)s, updated_at = now()
WHERE inspection_id = %(id)s
"""

_EXPORT = """
SELECT i.inspection_id::text, i.product_id, i.started_at, m.face, m.rel_path,
       COALESCE(i.human_result, ''), COALESCE(i.defect_type, ''), COALESCE(i.ai_result, ''), COALESCE(i.note, '')
FROM inspections i
JOIN images m ON m.inspection_id = i.inspection_id
WHERE i.started_at >= %(start)s AND i.started_at < %(end)s
  AND (NOT %(confirmed_only)s OR i.human_result IS NOT NULL)
ORDER BY i.started_at, i.inspection_id, m.face
"""

_DEFECT_TYPES = "SELECT code, name_ko FROM defect_types WHERE active ORDER BY code"


def _escape_like(text: str) -> str:
    """LIKE 검색에서 특별한 뜻을 갖는 문자(%, _, \\)를 글자 그대로 찾게 바꾼다."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _day_range(f: HistoryFilter) -> tuple[datetime, datetime]:
    """현지 날짜 기간을 [시작 시각, 끝 시각) 으로 바꾼다. (시간대 포함)"""
    start = datetime.combine(f.date_from, time.min).astimezone()
    end = datetime.combine(f.date_to + timedelta(days=1), time.min).astimezone()
    return start, end


class PostgresHistory:
    """이력 조회용 저장소. 연결은 필요할 때 만들고, 문제가 생기면 버리고 다음에 다시 만든다."""

    def __init__(self, config: DatabaseConfig) -> None:
        """접속 정보를 받는다. 이 시점에는 연결하지 않는다."""
        self._config = config
        self._conn: psycopg.Connection | None = None
        self._lock = threading.Lock()

    def _connection(self) -> psycopg.Connection:
        """살아 있는 연결을 돌려준다. 없으면 새로 만든다."""
        if self._conn is not None and not self._conn.closed:
            return self._conn
        cfg = self._config
        self._conn = psycopg.connect(
            host=cfg.host, port=cfg.port, dbname=cfg.name, user=cfg.user, password=cfg.password,
            sslmode=cfg.sslmode, connect_timeout=CONNECT_TIMEOUT_SECONDS, autocommit=True,
        )
        return self._conn

    def _drop_connection(self) -> None:
        """문제가 생긴 연결을 버린다."""
        if self._conn is not None:
            try:
                self._conn.close()
            except psycopg.Error:
                pass
            self._conn = None

    def _query(self, sql: str, params: object) -> list[tuple]:
        """SELECT 를 실행해 모든 행을 돌려준다. DB 오류는 HistoryError 로 바꾼다."""
        with self._lock:
            try:
                return self._connection().execute(sql, params).fetchall()
            except psycopg.Error as exc:
                self._drop_connection()
                logger.warning("이력 조회 실패: %s", exc)
                raise HistoryError("DB에서 읽지 못했습니다. 연결 상태를 확인하세요.") from exc

    def search(self, f: HistoryFilter) -> list[HistoryRow]:
        """조건에 맞는 검사를 최근 순으로 최대 MAX_ROWS 건 돌려준다."""
        start, end = _day_range(f)
        product = f.product_id.strip()
        rows = self._query(
            _SEARCH,
            {
                "start": start, "end": end, "product": product, "product_like": f"%{_escape_like(product)}%",
                "result": f.result if f.result in (Result.OK.value, Result.NG.value, UNCONFIRMED) else "",
                "limit": MAX_ROWS,
            },
        )
        return [
            HistoryRow(
                inspection_id=r[0], product_id=r[1], started_at=r[2],
                ai_result=Result(r[3]) if r[3] else None, human_result=Result(r[4]) if r[4] else None,
                defect_type=r[5], defect_name=r[6], note=r[7], face_count=r[8],
            )
            for r in rows
        ]

    def export_rows(self, date_from: date, date_to: date, confirmed_only: bool = True) -> list[ExportRow]:
        """운반(B)용: 기간 안의 이미지 1장당 한 줄. 기본은 사람이 확정한 검사만(학습 데이터는 라벨이 있어야 하므로)."""
        start, end = _day_range(HistoryFilter(date_from, date_to))
        rows = self._query(_EXPORT, {"start": start, "end": end, "confirmed_only": confirmed_only})
        return [ExportRow(*r) for r in rows]

    def face_paths(self, inspection_id: str) -> dict[int, str]:
        """검사 1건의 면별 이미지 상대 경로."""
        return {face: rel for face, rel in self._query(_FACES, (inspection_id,))}

    def defect_types(self) -> tuple[tuple[str, str], ...]:
        """사용 중인 불량 유형 (코드, 이름) 목록."""
        return tuple((code, name) for code, name in self._query(_DEFECT_TYPES, None))

    def update_review(self, inspection_id: str, result: Result, defect_type: str | None, note: str | None) -> None:
        """사람 판정을 고친다. OK 이면 불량 유형은 비우고, NG 이면 유형이 필요하다."""
        if result is Result.NG and not defect_type:
            raise HistoryError("NG 는 불량 유형을 선택해야 합니다")
        params = {
            "id": inspection_id, "result": result.value,
            "defect": defect_type if result is Result.NG else None, "note": (note or "").strip() or None,
        }
        with self._lock:
            try:
                cursor = self._connection().execute(_UPDATE_REVIEW, params)
                updated = cursor.rowcount
            except (psycopg.DataError, psycopg.IntegrityError) as exc:
                logger.error("판정 수정이 거부되었습니다 (검사 %s): %s", inspection_id, exc)
                raise HistoryError("DB 규칙에 맞지 않는 값입니다. 불량 유형을 확인하세요.") from exc
            except psycopg.Error as exc:
                self._drop_connection()
                logger.warning("판정 수정 실패 (검사 %s): %s", inspection_id, exc)
                raise HistoryError("DB에 저장하지 못했습니다. 연결 상태를 확인하세요.") from exc
        if updated != 1:
            raise HistoryError("해당 검사를 DB에서 찾지 못했습니다")
        logger.info("이력에서 판정 수정: 검사 %s -> %s %s", inspection_id[:8], result.value, params["defect"] or "")

    def close(self) -> None:
        """연결을 닫는다."""
        with self._lock:
            self._drop_connection()
