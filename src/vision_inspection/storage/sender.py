"""대기열의 기록을 DB로 보내는 백그라운드 담당. 실패하면 간격을 늘려가며 계속 다시 시도한다.

규칙 (docs/design/overview.md 5장)
- 오래된 기록부터 **순서대로** 보낸다. 앞 기록이 막히면 뒤 기록도 기다린다. (순서가 뒤집혀 최신 상태가 덮이는 일 방지)
- 연결 문제(TransientDbError)는 포기하지 않고 2초 → 4초 → 8초 … 최대 60초 간격으로 계속 시도한다. 성공하면 간격을 처음으로 되돌린다.
- 기록 자체의 문제(PermanentDbError, 깨진 파일)는 `_failed` 로 옮기고 **나머지는 계속** 보낸다.
- 전송은 됐는데 파일을 지우기 전에 프로그램이 꺼져도, 다시 보내면 DB가 같은 결과로 처리한다(멱등).
"""

from __future__ import annotations

import enum
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from vision_inspection.config import RetryConfig
from vision_inspection.storage.outbox import Outbox
from vision_inspection.storage.records import RecordError
from vision_inspection.storage.repository import (
    PermanentDbError,
    Repository,
    TransientDbError,
)

logger = logging.getLogger(__name__)

IDLE_POLL_SECONDS = 1.0  # 보낼 기록이 없을 때 새 기록을 확인하는 간격


class Step(enum.Enum):
    """process_once() 한 번의 결과."""

    SENT = "sent"  # 1건 전송 성공
    QUARANTINED = "quarantined"  # 보낼 수 없는 1건을 보관 폴더로 옮김
    IDLE = "idle"  # 보낼 기록이 없음
    BLOCKED = "blocked"  # 연결 문제로 보내지 못함. 나중에 다시 시도해야 함


@dataclass(frozen=True)
class SenderStatus:
    """화면 상태 표시줄에 보여줄 정보."""

    connected: bool | None  # None: 아직 시도한 적 없음
    pending: int
    failed: int
    last_success_at: datetime | None
    last_error: str | None


class OutboxSender:
    """대기열을 비우는 담당. start() 로 스레드를 시작하고 stop() 으로 끝낸다."""

    def __init__(
        self,
        outbox: Outbox,
        repository: Repository,
        retry: RetryConfig,
        on_status: Callable[[SenderStatus], None] | None = None,
        idle_poll_seconds: float = IDLE_POLL_SECONDS,
    ) -> None:
        """on_status 는 상태가 바뀔 때 부르는 함수(없어도 된다). 다른 스레드에서 불리므로 화면은 직접 건드리지 않는다."""
        self._outbox = outbox
        self._repo = repository
        self._retry = retry
        self._on_status = on_status
        self._idle_poll = idle_poll_seconds

        self._connected: bool | None = None
        self._last_success_at: datetime | None = None
        self._last_error: str | None = None
        self._delay = retry.min_seconds

        self._stop = threading.Event()
        self._wakeup = threading.Event()
        self._thread: threading.Thread | None = None

    # ---------- 상태 ----------

    @property
    def status(self) -> SenderStatus:
        """현재 상태."""
        return SenderStatus(
            connected=self._connected,
            pending=self._outbox.pending_count(),
            failed=self._outbox.failed_count(),
            last_success_at=self._last_success_at,
            last_error=self._last_error,
        )

    def _publish(self) -> None:
        """상태를 알린다. 알림 함수에서 오류가 나도 전송은 멈추지 않는다."""
        if self._on_status is None:
            return
        try:
            self._on_status(self.status)
        except Exception:
            logger.exception("상태 알림 처리 중 오류")

    # ---------- 한 건 처리 ----------

    def process_once(self) -> Step:
        """가장 오래된 기록 1건을 처리한다. 스레드 없이도 호출할 수 있어 테스트하기 쉽다."""
        pending = self._outbox.pending()
        if not pending:
            return Step.IDLE
        path = pending[0]

        try:
            inspection = self._outbox.read(path)
        except RecordError as exc:
            self._outbox.quarantine(path, f"읽을 수 없는 기록: {exc}")
            self._publish()
            return Step.QUARANTINED

        try:
            self._repo.upsert_inspection(inspection)
        except PermanentDbError as exc:
            self._outbox.quarantine(path, f"DB가 거부한 기록: {exc}")
            self._publish()
            return Step.QUARANTINED
        except TransientDbError as exc:
            return self._blocked(str(exc))
        except Exception as exc:  # 예상 못 한 오류도 기록을 잃지 않도록 보관하고 다시 시도한다
            logger.exception("전송 중 예상하지 못한 오류 (검사 %s)", inspection.inspection_id)
            return self._blocked(f"예상하지 못한 오류: {exc}")

        self._outbox.remove(path)
        self._connected = True
        self._last_success_at = datetime.now(UTC)
        self._last_error = None
        self._delay = self._retry.min_seconds
        logger.info("DB 전송 완료: 검사 %s", inspection.inspection_id)
        self._publish()
        return Step.SENT

    def _blocked(self, error: str) -> Step:
        """연결 문제로 막힌 상태를 기록한다."""
        changed = self._connected is not False or self._last_error != error
        self._connected = False
        self._last_error = error
        if changed:
            self._publish()
        return Step.BLOCKED

    # ---------- 스레드 ----------

    def start(self) -> None:
        """전송 스레드를 시작한다. 이미 돌고 있으면 아무것도 하지 않는다."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="outbox-sender", daemon=True)
        self._thread.start()
        logger.info("DB 전송 스레드를 시작했습니다 (대기 %d건)", self._outbox.pending_count())

    def stop(self, timeout: float = 5.0) -> None:
        """전송 스레드를 멈추고 끝날 때까지 기다린다. 대기열에 남은 기록은 다음 실행 때 이어서 보낸다."""
        self._stop.set()
        self._wakeup.set()
        if self._thread is not None:
            self._thread.join(timeout)
            if self._thread.is_alive():
                logger.warning("DB 전송 스레드가 %.1f초 안에 끝나지 않았습니다", timeout)
            self._thread = None

    def notify(self) -> None:
        """새 기록이 대기열에 들어왔음을 알려서 바로 보내게 한다."""
        self._wakeup.set()

    def _run(self) -> None:
        """스레드 본체: 보낼 것이 있으면 계속 보내고, 막히면 간격을 늘려 기다린다."""
        while not self._stop.is_set():
            try:
                step = self.process_once()
            except Exception:  # 스레드가 죽으면 영영 전송되지 않으므로 어떤 오류도 삼키고 계속한다
                logger.exception("전송 스레드에서 예상하지 못한 오류")
                step = Step.BLOCKED

            if step in (Step.SENT, Step.QUARANTINED):
                continue
            if step is Step.IDLE:
                self._wakeup.wait(self._idle_poll)
                self._wakeup.clear()
            else:  # BLOCKED
                self._stop.wait(self._delay)
                self._delay = min(self._delay * 2, self._retry.max_seconds)
