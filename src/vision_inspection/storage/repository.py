"""PostgreSQL 에 검사 기록을 쓴다. SQL 은 이 파일에만 둔다.

오류를 두 종류로 나눠서 재전송 담당(sender)이 판단할 수 있게 한다.
- TransientDbError : 연결 문제 등. 기록은 멀쩡하므로 **나중에 다시 보낸다.**
- PermanentDbError : 기록 자체가 잘못됨(값 규칙 위반, 없는 불량 유형 등). 다시 보내도 소용없다.
  판단이 애매한 오류(권한, 표 없음 등)는 Transient 로 취급한다. 기록을 잃는 것보다 계속 보관하는 쪽이 안전하다.
설계 근거: docs/design/db-schema.md 4장
"""

from __future__ import annotations

import logging
import threading
from typing import Protocol

import psycopg

from vision_inspection.config import DatabaseConfig
from vision_inspection.domain.models import FaceImage, Inspection

logger = logging.getLogger(__name__)

CONNECT_TIMEOUT_SECONDS = 5

# 검사 1건. 다시 보내도 결과가 같다(멱등).
# 사람 판정은 새 기록에 값이 있을 때만 갱신한다. 촬영 직후 기록(사람 판정 없음)이 늦게 다시 와도
# 이미 확정된 사람 판정을 지우지 않는다. 세 열(판정, 유형, 시각)은 항상 함께 바뀐다.
_UPSERT_INSPECTION = """
INSERT INTO inspections
    (inspection_id, product_id, started_at, ai_result, ai_score, ai_model,
     human_result, defect_type, reviewed_at, note)
VALUES
    (%(inspection_id)s, %(product_id)s, %(started_at)s, %(ai_result)s, %(ai_score)s, %(ai_model)s,
     %(human_result)s, %(defect_type)s, %(reviewed_at)s, %(note)s)
ON CONFLICT (inspection_id) DO UPDATE SET
    ai_result    = COALESCE(EXCLUDED.ai_result, inspections.ai_result),
    ai_score     = COALESCE(EXCLUDED.ai_score,  inspections.ai_score),
    ai_model     = COALESCE(EXCLUDED.ai_model,  inspections.ai_model),
    human_result = CASE WHEN EXCLUDED.human_result IS NOT NULL THEN EXCLUDED.human_result ELSE inspections.human_result END,
    defect_type  = CASE WHEN EXCLUDED.human_result IS NOT NULL THEN EXCLUDED.defect_type  ELSE inspections.defect_type  END,
    reviewed_at  = CASE WHEN EXCLUDED.human_result IS NOT NULL THEN EXCLUDED.reviewed_at  ELSE inspections.reviewed_at  END,
    note         = COALESCE(EXCLUDED.note, inspections.note),
    updated_at   = now()
"""

_UPSERT_IMAGE = """
INSERT INTO images (inspection_id, face, rel_path, captured_at, ai_result, ai_score)
VALUES (%(inspection_id)s, %(face)s, %(rel_path)s, %(captured_at)s, %(ai_result)s, %(ai_score)s)
ON CONFLICT (inspection_id, face) DO UPDATE SET
    rel_path    = EXCLUDED.rel_path,
    captured_at = EXCLUDED.captured_at,
    ai_result   = COALESCE(EXCLUDED.ai_result, images.ai_result),
    ai_score    = COALESCE(EXCLUDED.ai_score,  images.ai_score)
"""


class DbError(Exception):
    """DB 쓰기 실패의 공통 부모."""


class TransientDbError(DbError):
    """일시적인 오류(연결 끊김 등). 나중에 다시 시도하면 성공할 수 있다."""


class PermanentDbError(DbError):
    """기록 자체의 문제. 다시 시도해도 성공하지 않는다."""


class Repository(Protocol):
    """검사 기록 저장소가 지켜야 할 약속. 테스트에서는 가짜로 바꿔 끼운다."""

    def upsert_inspection(self, inspection: Inspection) -> None:
        """검사 1건(면 이미지 포함)을 저장한다. 같은 검사를 다시 보내도 안전해야 한다."""
        ...


class PostgresRepository:
    """PostgreSQL 구현. 연결은 처음 필요할 때 만들고, 끊기면 다음 호출에서 다시 만든다."""

    def __init__(self, config: DatabaseConfig) -> None:
        """접속 정보를 받는다. 이 시점에는 연결하지 않는다."""
        self._config = config
        self._conn: psycopg.Connection | None = None
        self._lock = threading.Lock()

    def _connection(self) -> psycopg.Connection:
        """살아 있는 연결을 돌려준다. 없거나 닫혔으면 새로 만든다."""
        if self._conn is not None and not self._conn.closed:
            return self._conn
        cfg = self._config
        self._conn = psycopg.connect(
            host=cfg.host,
            port=cfg.port,
            dbname=cfg.name,
            user=cfg.user,
            password=cfg.password,
            sslmode=cfg.sslmode,
            connect_timeout=CONNECT_TIMEOUT_SECONDS,
            autocommit=True,
        )
        logger.info("DB에 연결했습니다 (%s:%d/%s)", cfg.host, cfg.port, cfg.name)
        return self._conn

    def _drop_connection(self) -> None:
        """문제가 생긴 연결을 버린다. 다음 호출에서 새로 연결한다."""
        if self._conn is not None:
            try:
                self._conn.close()
            except psycopg.Error:
                pass
            self._conn = None

    def upsert_inspection(self, inspection: Inspection) -> None:
        """검사 1건과 면 이미지를 한 트랜잭션으로 저장한다. (전부 저장되거나 전부 안 되거나)"""
        with self._lock:
            try:
                conn = self._connection()
                with conn.transaction():
                    conn.execute(_UPSERT_INSPECTION, self._inspection_params(inspection))
                    for face in inspection.faces:
                        conn.execute(_UPSERT_IMAGE, self._image_params(inspection, face))
            except (psycopg.DataError, psycopg.IntegrityError) as exc:
                logger.error("DB가 기록을 거부했습니다 (검사 %s): %s", inspection.inspection_id, exc)
                raise PermanentDbError(f"기록이 DB 규칙에 맞지 않습니다: {exc}") from exc
            except psycopg.Error as exc:
                self._drop_connection()
                logger.warning("DB 쓰기 실패, 나중에 다시 시도합니다 (검사 %s): %s", inspection.inspection_id, exc)
                raise TransientDbError(f"DB에 쓰지 못했습니다: {exc}") from exc

    def close(self) -> None:
        """연결을 닫는다."""
        with self._lock:
            self._drop_connection()

    @staticmethod
    def _inspection_params(i: Inspection) -> dict[str, object]:
        """검사 기록을 SQL 인자로 바꾼다."""
        return {
            "inspection_id": i.inspection_id,
            "product_id": i.product_id,
            "started_at": i.started_at,
            "ai_result": i.ai_result.value if i.ai_result else None,
            "ai_score": i.ai_score,
            "ai_model": i.ai_model,
            "human_result": i.human_result.value if i.human_result else None,
            "defect_type": i.defect_type,
            "reviewed_at": i.reviewed_at,
            "note": i.note,
        }

    @staticmethod
    def _image_params(i: Inspection, face: FaceImage) -> dict[str, object]:
        """면 이미지를 SQL 인자로 바꾼다."""
        return {
            "inspection_id": i.inspection_id,
            "face": face.face,
            "rel_path": face.rel_path,
            "captured_at": face.captured_at,
            "ai_result": face.ai_result.value if face.ai_result else None,
            "ai_score": face.ai_score,
        }
