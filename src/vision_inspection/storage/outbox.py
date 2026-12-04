"""재전송 대기열(outbox): DB에 보낼 기록을 파일로 먼저 쌓아 두는 곳.

- 기록 1건 = JSON 파일 1개. 임시 파일에 쓰고 이름을 바꿔서 저장하므로 전원이 꺼져도 반쪽 파일이 남지 않는다.
- 파일 이름이 시간 순서(+순번)라서 이름순으로 보내면 만든 순서대로 보내진다.
- 재시도해도 소용없는 기록은 `_failed` 폴더로 옮겨서 보관한다. (지우지 않는다)
설계 근거: docs/design/overview.md 5장
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
import uuid
from pathlib import Path

from vision_inspection.domain.models import Inspection
from vision_inspection.storage.records import (
    RecordError,
    inspection_from_record,
    inspection_to_record,
)

logger = logging.getLogger(__name__)

FAILED_DIR_NAME = "_failed"
RECORD_SUFFIX = ".json"
TEMP_SUFFIX = ".tmp"


class OutboxError(Exception):
    """대기열 파일을 쓰지 못했을 때 발생한다."""


class Outbox:
    """대기열 폴더를 다룬다. 여러 스레드에서 put()을 불러도 안전하다."""

    def __init__(self, directory: Path) -> None:
        """directory 는 대기열 폴더. 없으면 만들고, 이전 실행에서 남은 임시 파일은 지운다."""
        self._dir = directory
        self._failed_dir = directory / FAILED_DIR_NAME
        self._lock = threading.Lock()
        self._last_seq = 0
        try:
            self._failed_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            logger.error("대기열 폴더를 만들 수 없습니다: %s (%s)", directory, exc)
            raise OutboxError(f"대기열 폴더를 만들 수 없습니다: {directory}") from exc
        for stale in self._dir.glob(f"*{RECORD_SUFFIX}{TEMP_SUFFIX}"):
            stale.unlink(missing_ok=True)

    @property
    def directory(self) -> Path:
        """대기열 폴더."""
        return self._dir

    def _next_seq(self) -> int:
        """항상 커지는 순번을 돌려준다. (시계가 뒤로 가도 순서가 뒤집히지 않게 한다)"""
        with self._lock:
            self._last_seq = max(self._last_seq + 1, time.time_ns())
            return self._last_seq

    def put(self, inspection: Inspection) -> Path:
        """검사 기록의 현재 상태를 대기열에 쓴다. 디스크에 반영된 뒤에 돌아온다."""
        record = inspection_to_record(inspection)  # 시간대 없는 시각이면 RecordError
        name = f"{self._next_seq():020d}_{inspection.inspection_id.hex}_{uuid.uuid4().hex[:6]}{RECORD_SUFFIX}"
        target = self._dir / name
        temp = target.with_name(target.name + TEMP_SUFFIX)
        try:
            with open(temp, "w", encoding="utf-8") as f:
                json.dump(record, f, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp, target)
        except OSError as exc:
            logger.error("대기열에 쓰지 못했습니다: %s (%s)", target, exc)
            temp.unlink(missing_ok=True)
            raise OutboxError(f"대기열에 기록을 쓰지 못했습니다: {exc}") from exc
        logger.info("대기열에 추가: 검사 %s", inspection.inspection_id)
        return target

    def pending(self) -> list[Path]:
        """보낼 기록 파일을 오래된 순서로 돌려준다."""
        return sorted(p for p in self._dir.glob(f"*{RECORD_SUFFIX}") if p.is_file())

    def pending_count(self) -> int:
        """보낼 기록 수."""
        return len(self.pending())

    def failed_count(self) -> int:
        """`_failed` 에 보관된 기록 수."""
        return sum(1 for _ in self._failed_dir.glob(f"*{RECORD_SUFFIX}"))

    def read(self, path: Path) -> Inspection:
        """대기열 파일을 읽어 검사 기록으로 복원한다. 읽을 수 없으면 RecordError."""
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise RecordError(f"대기열 파일을 읽을 수 없습니다: {path.name} ({exc})") from exc
        return inspection_from_record(record)

    def remove(self, path: Path) -> None:
        """전송이 끝난 기록을 지운다."""
        path.unlink(missing_ok=True)

    def quarantine(self, path: Path, reason: str) -> Path:
        """재시도해도 소용없는 기록을 `_failed` 로 옮기고 이유를 옆에 적어 둔다."""
        target = self._failed_dir / path.name
        os.replace(path, target)
        target.with_name(target.name + ".reason.txt").write_text(reason, encoding="utf-8")
        logger.error("전송할 수 없는 기록을 보관 폴더로 옮김: %s (이유: %s)", target.name, reason)
        return target
