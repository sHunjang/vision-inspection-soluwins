"""검사 흐름: 촬영 → 이미지 저장 → 대기열 기록 → 사람 판정 확정.

핵심 원칙 (docs/design/overview.md 4장)
- **이미지를 먼저 디스크에 저장**하고, 그다음 기록을 대기열에 쓴다. DB나 AI가 실패해도 데이터는 남는다.
- 촬영 직후에 '미확정' 기록을 바로 대기열에 넣는다. 작업자가 Esc 로 취소하거나 프로그램이 꺼져도 촬영 사실은 남는다.
- 사람 판정을 확정하면 같은 검사 ID 로 다시 대기열에 쓴다. (DB 쪽은 같은 ID 를 덮어쓰는 방식이라 안전하다)
- 화면(PySide6)을 import 하지 않는다. 상태 변화는 일반 함수(콜백)로 알리고, 화면 쪽 연결부가 Qt 신호로 바꾼다.

상태 흐름:  IDLE --start--> CAPTURING --성공--> AWAITING_REVIEW --확정/취소--> IDLE
                              └ 실패 ─────────────> IDLE
"""

from __future__ import annotations

import copy
import enum
import logging
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Protocol

from vision_inspection.camera.manager import Snapshot
from vision_inspection.config import AlertConfig, InspectionConfig
from vision_inspection.domain.models import FaceImage, Inspection, Result
from vision_inspection.inference.base import Inferencer, InferenceResult
from vision_inspection.storage.image_store import ImageStoreError
from vision_inspection.storage.outbox import OutboxError

logger = logging.getLogger(__name__)

DISK_BLOCK_GB = 1.0  # 디스크 여유가 이보다 적으면 촬영을 막는다


class ServiceState(enum.Enum):
    """검사 흐름의 현재 상태."""

    IDLE = "idle"  # 촬영 대기
    CAPTURING = "capturing"  # 촬영과 저장 중
    AWAITING_REVIEW = "awaiting_review"  # 촬영 끝, 작업자의 판정을 기다림


class InspectionError(Exception):
    """검사 흐름 오류의 공통 부모. 메시지는 화면에 그대로 보여줄 수 있다."""


class InvalidStateError(InspectionError):
    """지금 상태에서 할 수 없는 동작을 요청했을 때."""


class CaptureError(InspectionError):
    """촬영이나 저장에 실패했을 때."""


@dataclass(frozen=True)
class ServiceEvent:
    """화면에 알릴 변화. state 는 현재 상태, message 가 있으면 작업자에게 보여줄 안내나 경고다."""

    state: ServiceState
    inspection: Inspection | None
    message: str | None = None
    level: str = "info"  # info / warning / error


class Capturer(Protocol):
    """촬영 담당(CameraManager)이 지켜야 할 약속."""

    def snapshot(self) -> Snapshot:
        """5면의 최신 프레임을 가져온다."""
        ...


class ImageSaver(Protocol):
    """이미지 저장 담당(ImageStore)이 지켜야 할 약속."""

    def save(
        self,
        image,
        *,
        inspection_id: uuid.UUID,
        product_id: str,
        started_at: datetime,
        face: int,
        captured_at: datetime,
    ) -> FaceImage:
        """이미지 1장을 저장하고 DB 에 기록할 정보를 돌려준다."""
        ...

    def free_gb(self) -> float:
        """저장 디스크의 남은 용량(GB)."""
        ...


class RecordQueue(Protocol):
    """기록 대기열(Outbox)이 지켜야 할 약속."""

    def put(self, inspection: Inspection) -> Path:
        """검사 기록의 현재 상태를 대기열에 쓴다."""
        ...


def _local_now() -> datetime:
    """시간대가 있는 현재 시각(이 PC의 지역 시간)."""
    return datetime.now().astimezone()


class InspectionService:
    """검사 1건의 진행을 관리한다. 한 번에 한 건만 진행할 수 있다."""

    def __init__(
        self,
        capturer: Capturer,
        image_saver: ImageSaver,
        record_queue: RecordQueue,
        inspection_config: InspectionConfig,
        alert_config: AlertConfig,
        on_event: Callable[[ServiceEvent], None] | None = None,
        on_record_queued: Callable[[], None] | None = None,
        inferencer: Inferencer | None = None,
        clock: Callable[[], datetime] = _local_now,
    ) -> None:
        """on_event 는 상태 변화와 경고를 받는 함수, on_record_queued 는 기록이 대기열에 들어갈 때마다 불리는 함수(재전송 담당 깨우기),
        inferencer 는 AI 판정 담당(없으면 AI 판정을 하지 않는다). AI 가 실패해도 촬영과 사람 판정은 계속된다."""
        self._capturer = capturer
        self._images = image_saver
        self._queue = record_queue
        self._inspection_config = inspection_config
        self._alert_config = alert_config
        self._on_event = on_event
        self._on_record_queued = on_record_queued
        self._inferencer = inferencer
        self._clock = clock

        self._lock = threading.Lock()
        self._state = ServiceState.IDLE
        self._current: Inspection | None = None  # 판정을 기다리는 검사
        self._last_confirmed: Inspection | None = None  # 직전에 확정한 검사 (수정용)

    # ---------- 조회 ----------

    @property
    def state(self) -> ServiceState:
        """현재 상태."""
        return self._state

    @property
    def current(self) -> Inspection | None:
        """판정을 기다리는 검사. 없으면 None."""
        return self._current

    @property
    def last_confirmed(self) -> Inspection | None:
        """직전에 확정한 검사. 새 검사를 시작하면 None 이 된다."""
        return self._last_confirmed

    # ---------- 동작 ----------

    def start_inspection(self, product_id: str) -> Inspection:
        """촬영해서 5면 이미지를 저장하고 '미확정' 기록을 대기열에 넣는다. 성공하면 판정 대기 상태가 된다.

        실패하면 CaptureError(촬영 불가, 저장 실패 등)를 내고 상태는 IDLE 로 돌아간다.
        제품 ID 가 비어 있으면 촬영하기 전에 ValueError 로 거부한다.
        """
        with self._lock:
            if self._state is not ServiceState.IDLE:
                raise InvalidStateError(self._busy_message())
            inspection = Inspection(product_id=product_id, started_at=self._clock())  # 빈 제품 ID 는 여기서 거부
            self._state = ServiceState.CAPTURING
            self._last_confirmed = None
        self._emit(ServiceEvent(ServiceState.CAPTURING, inspection))  # 알림은 락 밖에서: 받는 쪽이 서비스를 다시 불러도 멈추지 않는다

        try:
            self._capture_and_record(inspection)
        except InspectionError as exc:
            self._finish(ServiceState.IDLE, None, str(exc), "error")
            raise
        except Exception as exc:  # 예상 못 한 오류도 상태를 IDLE 로 되돌려 화면이 멈추지 않게 한다
            logger.exception("촬영 중 예상하지 못한 오류")
            self._finish(ServiceState.IDLE, None, f"촬영 중 오류가 발생했습니다: {exc}", "error")
            raise CaptureError(f"촬영 중 오류가 발생했습니다: {exc}") from exc

        self._finish(ServiceState.AWAITING_REVIEW, inspection)
        return inspection

    def confirm(self, result: Result, defect_type: str | None = None) -> Inspection:
        """작업자가 OK/NG 를 확정한다. NG 는 불량 유형이 필요하다(없으면 ValueError, 상태 변화 없음)."""
        with self._lock:
            if self._state is not ServiceState.AWAITING_REVIEW or self._current is None:
                raise InvalidStateError("판정할 검사가 없습니다. 먼저 촬영하세요")
            confirmed = self._confirmed_copy(self._current, result, defect_type)
            self._queue_record(confirmed)  # 실패하면 예외가 나가고, 현재 검사는 확정 전 상태 그대로 남는다
            self._last_confirmed = confirmed
            self._current = None
        self._finish(ServiceState.IDLE, confirmed, f"{result.value} 확정", "info")
        return confirmed

    def cancel(self) -> None:
        """판정하지 않고 대기 상태로 돌아간다. 이미 저장된 이미지와 '미확정' 기록은 지우지 않는다."""
        with self._lock:
            if self._state is not ServiceState.AWAITING_REVIEW:
                raise InvalidStateError("취소할 검사가 없습니다")
            cancelled = self._current
            self._current = None
        logger.info("검사를 판정 없이 종료: %s", cancelled.inspection_id if cancelled else None)
        self._finish(ServiceState.IDLE, cancelled, "판정 없이 종료 (미확정으로 기록됨)", "warning")

    def recapture(self) -> Inspection:
        """현재 검사를 판정 없이 닫고, 같은 제품을 다시 촬영한다. 이전 촬영은 '미확정'으로 남는다."""
        if self._current is None:
            raise InvalidStateError("다시 촬영할 검사가 없습니다")
        product_id = self._current.product_id
        self.cancel()
        return self.start_inspection(product_id)

    def amend_last(self, result: Result, defect_type: str | None = None) -> Inspection:
        """직전에 확정한 검사의 판정을 고친다. 새 검사를 시작한 뒤에는 쓸 수 없다. (이력 화면에서는 따로 고친다)"""
        with self._lock:
            if self._state is not ServiceState.IDLE:
                raise InvalidStateError(self._busy_message())
            if self._last_confirmed is None:
                raise InvalidStateError("고칠 직전 검사가 없습니다")
            amended = self._confirmed_copy(self._last_confirmed, result, defect_type)
            self._queue_record(amended)
            self._last_confirmed = amended
        self._emit(ServiceEvent(ServiceState.IDLE, amended, f"{result.value} 로 수정", "info"))
        return amended

    # ---------- 내부 ----------

    def _busy_message(self) -> str:
        """현재 상태에 맞는 '지금은 할 수 없음' 안내."""
        if self._state is ServiceState.CAPTURING:
            return "촬영 중입니다. 잠시 기다리세요"
        return "판정을 기다리는 검사가 있습니다. 먼저 OK/NG 를 확정하거나 취소하세요"

    def _confirmed_copy(self, source: Inspection, result: Result, defect_type: str | None) -> Inspection:
        """원본은 건드리지 않고 복사본에 판정을 적용한다. (이후 기록에 실패해도 원본이 오염되지 않는다)"""
        candidate = copy.deepcopy(source)
        candidate.confirm(result, self._clock(), defect_type)  # NG 인데 유형이 없으면 ValueError
        return candidate

    def _capture_and_record(self, inspection: Inspection) -> None:
        """디스크 확인 → 촬영 → 이미지 저장 → 기록 대기열 쓰기. 하나라도 실패하면 CaptureError."""
        free = self._images.free_gb()
        if free < DISK_BLOCK_GB:
            raise CaptureError(f"디스크 여유 공간이 부족해 촬영할 수 없습니다 ({free:.1f} GB 남음)")
        if free < self._alert_config.disk_free_warn_gb:
            self._emit(ServiceEvent(self._state, inspection, f"디스크 여유 공간이 적습니다 ({free:.0f} GB 남음)", "warning"))

        snapshot = self._capturer.snapshot()
        if snapshot.problems and not self._inspection_config.allow_missing_faces:
            raise CaptureError(f"촬영할 수 없습니다. {snapshot.problem_text()}")
        if not snapshot.frames:
            raise CaptureError(f"촬영할 수 있는 면이 없습니다. {snapshot.problem_text()}")
        if snapshot.problems:
            self._emit(ServiceEvent(self._state, inspection, f"일부 면 없이 촬영합니다. {snapshot.problem_text()}", "warning"))

        ai = self._run_ai(snapshot, inspection)
        for face, frame in sorted(snapshot.frames.items()):
            try:
                saved = self._images.save(
                    frame.image,
                    inspection_id=inspection.inspection_id,
                    product_id=inspection.product_id,
                    started_at=inspection.started_at,
                    face=face,
                    captured_at=frame.captured_at,
                )
            except ImageStoreError as exc:
                raise CaptureError(f"이미지를 저장하지 못했습니다 (면 {face}): {exc}") from exc
            if ai is not None and face in ai.verdicts:
                verdict = ai.verdicts[face]
                saved = replace(saved, ai_result=verdict.result, ai_score=verdict.score)
            inspection.add_face(saved)

        self._queue_record(inspection)  # 이미지가 모두 디스크에 있는 상태에서 기록한다

    def _run_ai(self, snapshot: Snapshot, inspection: Inspection) -> InferenceResult | None:
        """촬영한 면을 AI 로 판정해 검사 기록에 적는다. 추론기가 없거나 실패하면 None (사람 판정만 진행하고 실패는 화면에 알린다)."""
        if self._inferencer is None:
            return None
        try:
            result = self._inferencer.predict({face: frame.image for face, frame in snapshot.frames.items()})
        except Exception:
            logger.exception("AI 판정에 실패했습니다 (검사 %s). 사람 판정만 진행합니다", inspection.inspection_id)
            self._emit(ServiceEvent(self._state, inspection, "AI 판정에 실패했습니다. 사람이 판정해 주세요", "warning"))
            return None
        inspection.ai_result = result.result
        inspection.ai_score = result.score
        inspection.ai_model = result.model_version
        return result

    def _queue_record(self, inspection: Inspection) -> None:
        """기록을 대기열에 쓰고 재전송 담당을 깨운다. 쓰지 못하면 CaptureError."""
        try:
            self._queue.put(inspection)
        except OutboxError as exc:
            raise CaptureError(f"기록을 저장하지 못했습니다: {exc}") from exc
        if self._on_record_queued is not None:
            try:
                self._on_record_queued()
            except Exception:
                logger.exception("재전송 담당 깨우기 중 오류")

    def _finish(self, state: ServiceState, inspection: Inspection | None, message: str | None = None, level: str = "info") -> None:
        """상태를 확정하고 알린다."""
        with self._lock:
            self._state = state
            if state is ServiceState.AWAITING_REVIEW:
                self._current = inspection
        self._emit(ServiceEvent(state, inspection, message, level))

    def _emit(self, event: ServiceEvent) -> None:
        """화면에 알린다. 알림 함수에서 오류가 나도 검사 흐름은 멈추지 않는다."""
        if self._on_event is None:
            return
        try:
            self._on_event(event)
        except Exception:
            logger.exception("상태 알림 처리 중 오류")
