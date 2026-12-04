"""core/inspection_service.py 테스트: 촬영 → 저장 → 기록 → 확정 흐름과 실패 처리.

이미지 저장과 대기열은 실제 구현(임시 폴더)을, 카메라는 가짜를 쓴다.
"""

from __future__ import annotations

import threading
import time
from datetime import UTC, datetime

import numpy as np
import pytest
from fakes import make_frame

from vision_inspection.camera.manager import Snapshot
from vision_inspection.config import AlertConfig, InspectionConfig
from vision_inspection.core.inspection_service import (
    DISK_BLOCK_GB,
    CaptureError,
    InspectionService,
    InvalidStateError,
    ServiceEvent,
    ServiceState,
)
from vision_inspection.domain.models import Result
from vision_inspection.storage.image_store import ImageStore, ImageStoreError
from vision_inspection.storage.outbox import Outbox, OutboxError

CLOCK_TIME = datetime(2026, 12, 4, 9, 0, tzinfo=UTC)


class FakeCapturer:
    """정해 둔 촬영 결과를 돌려주는 가짜 카메라 관리자."""

    def __init__(self, missing: tuple[int, ...] = ()) -> None:
        """missing 에 적은 면은 '연결 끊김'으로 빠진다."""
        self.missing = missing
        self.calls = 0
        self.gate: threading.Event | None = None  # 설정하면 snapshot() 이 열릴 때까지 기다린다

    def snapshot(self) -> Snapshot:
        """5면(missing 제외)의 작은 이미지를 돌려준다."""
        self.calls += 1
        if self.gate is not None:
            self.gate.wait(5)
        frames, problems = {}, {}
        for face in range(1, 6):
            if face in self.missing:
                problems[face] = "연결 끊김"
            else:
                frame = make_frame(time.monotonic())
                frames[face] = type(frame)(image=np.full((8, 8, 3), face * 30, dtype=np.uint8), received_at=frame.received_at, captured_at=CLOCK_TIME)
        return Snapshot(frames=frames, problems=problems)


@pytest.fixture
def env(tmp_path):
    """서비스와 부품들을 한 벌로 만든다."""
    capturer = FakeCapturer()
    store = ImageStore(tmp_path / "images")
    outbox = Outbox(tmp_path / "outbox")
    events: list[ServiceEvent] = []
    queued: list[int] = []
    service = InspectionService(
        capturer, store, outbox,
        InspectionConfig(allow_missing_faces=False),
        AlertConfig(outbox_warn_count=50, disk_free_warn_gb=1),
        on_event=events.append,
        on_record_queued=lambda: queued.append(1),
        clock=lambda: CLOCK_TIME,
    )
    return {"service": service, "capturer": capturer, "store": store, "outbox": outbox, "events": events, "queued": queued, "tmp": tmp_path}


def _records(outbox: Outbox):
    """대기열의 기록들을 오래된 순서로 읽는다."""
    return [outbox.read(p) for p in outbox.pending()]


# ---------- 정상 흐름 ----------

def test_start_saves_images_and_queues_unconfirmed_record(env):
    """촬영하면 5면 이미지가 저장되고 '미확정' 기록이 대기열에 들어가며 판정 대기 상태가 된다."""
    service, store, outbox = env["service"], env["store"], env["outbox"]
    insp = service.start_inspection("P0001")

    assert service.state is ServiceState.AWAITING_REVIEW
    assert service.current is insp
    assert len(insp.faces) == 5
    assert all((store.root / f.rel_path).is_file() for f in insp.faces)
    (record,) = _records(outbox)
    assert record.inspection_id == insp.inspection_id
    assert record.human_result is None
    assert len(record.faces) == 5
    assert insp.started_at.tzinfo is not None


def test_confirm_ok_queues_second_record(env):
    """OK 확정하면 같은 검사 ID 의 기록이 한 번 더 대기열에 들어가고 대기 상태로 돌아간다."""
    service, outbox = env["service"], env["outbox"]
    insp = service.start_inspection("P0001")
    confirmed = service.confirm(Result.OK)

    assert service.state is ServiceState.IDLE
    assert service.current is None
    assert service.last_confirmed is confirmed
    first, second = _records(outbox)
    assert first.inspection_id == second.inspection_id == insp.inspection_id
    assert first.human_result is None
    assert second.human_result is Result.OK
    assert second.reviewed_at is not None
    assert len(second.faces) == 5


def test_confirm_ng_with_defect_type(env):
    """NG 는 불량 유형과 함께 기록된다."""
    service, outbox = env["service"], env["outbox"]
    service.start_inspection("P0001")
    service.confirm(Result.NG, "solder")
    assert _records(outbox)[-1].defect_type == "solder"


def test_record_queued_callback_called_each_time(env):
    """기록이 대기열에 들어갈 때마다 재전송 담당을 깨운다."""
    service = env["service"]
    service.start_inspection("P0001")
    service.confirm(Result.OK)
    assert len(env["queued"]) == 2


def test_events_in_order(env):
    """상태 변화가 촬영 중 → 판정 대기 → 대기 순서로 알려진다."""
    service = env["service"]
    service.start_inspection("P0001")
    service.confirm(Result.OK)
    assert [e.state for e in env["events"]] == [ServiceState.CAPTURING, ServiceState.AWAITING_REVIEW, ServiceState.IDLE]
    assert env["events"][-1].message == "OK 확정"


def test_many_inspections_in_a_row(env):
    """검사를 연달아 해도 매번 새 검사 ID 로 기록된다."""
    service, outbox = env["service"], env["outbox"]
    for i in range(5):
        service.start_inspection(f"P{i}")
        service.confirm(Result.OK)
    records = _records(outbox)
    assert len(records) == 10
    assert len({r.inspection_id for r in records}) == 5


def test_product_id_with_illegal_chars_still_saves(env):
    """바코드 값에 위험한 문자가 있어도 안전한 경로로 저장된다."""
    insp = env["service"].start_inspection("A/B:..\\C")
    store = env["store"]
    assert all((store.root / f.rel_path).is_file() for f in insp.faces)


# ---------- 잘못된 사용 ----------

def test_confirm_ng_without_defect_type_rejected_and_state_kept(env):
    """NG 에 불량 유형이 없으면 거부되고, 판정 대기 상태와 대기열은 그대로다."""
    service, outbox = env["service"], env["outbox"]
    service.start_inspection("P0001")
    with pytest.raises(ValueError):
        service.confirm(Result.NG)
    assert service.state is ServiceState.AWAITING_REVIEW
    assert service.current.human_result is None
    assert len(_records(outbox)) == 1
    service.confirm(Result.NG, "solder")  # 이어서 정상 확정할 수 있다


def test_start_while_awaiting_review_rejected(env):
    """판정을 기다리는 검사가 있으면 새 촬영을 거부한다."""
    service = env["service"]
    service.start_inspection("P0001")
    with pytest.raises(InvalidStateError, match="판정"):
        service.start_inspection("P0002")
    assert env["capturer"].calls == 1


def test_confirm_and_cancel_when_idle_rejected(env):
    """검사가 없을 때 확정이나 취소는 거부된다."""
    with pytest.raises(InvalidStateError):
        env["service"].confirm(Result.OK)
    with pytest.raises(InvalidStateError):
        env["service"].cancel()


def test_empty_product_id_rejected_before_capture(env):
    """제품 ID 가 비어 있으면 촬영하기 전에 거부한다. (쓸모없는 사진을 찍지 않는다)"""
    with pytest.raises(ValueError):
        env["service"].start_inspection("   ")
    assert env["capturer"].calls == 0
    assert env["service"].state is ServiceState.IDLE


def test_concurrent_start_rejected(env):
    """촬영 중에 또 촬영을 요청하면 거부된다."""
    service, capturer = env["service"], env["capturer"]
    capturer.gate = threading.Event()
    results: list[object] = []
    t = threading.Thread(target=lambda: results.append(service.start_inspection("P0001")))
    t.start()
    deadline = time.monotonic() + 3
    while service.state is not ServiceState.CAPTURING and time.monotonic() < deadline:
        time.sleep(0.005)
    with pytest.raises(InvalidStateError, match="촬영 중"):
        service.start_inspection("P0002")
    capturer.gate.set()
    t.join(5)
    assert service.state is ServiceState.AWAITING_REVIEW
    assert len(results) == 1


# ---------- 취소와 다시 촬영 ----------

def test_cancel_keeps_unconfirmed_record_and_images(env):
    """취소해도 이미 저장된 이미지와 '미확정' 기록은 남는다. (촬영한 사실을 잃지 않는다)"""
    service, store, outbox = env["service"], env["store"], env["outbox"]
    insp = service.start_inspection("P0001")
    service.cancel()
    assert service.state is ServiceState.IDLE
    assert service.current is None
    assert len(_records(outbox)) == 1
    assert all((store.root / f.rel_path).is_file() for f in insp.faces)
    assert env["events"][-1].level == "warning"


def test_recapture_makes_new_inspection_same_product(env):
    """다시 촬영하면 같은 제품으로 새 검사가 만들어지고, 이전 촬영은 미확정으로 남는다."""
    service, outbox = env["service"], env["outbox"]
    first = service.start_inspection("P0001")
    second = service.recapture()
    assert second.product_id == "P0001"
    assert second.inspection_id != first.inspection_id
    assert service.state is ServiceState.AWAITING_REVIEW
    ids = [r.inspection_id for r in _records(outbox)]
    assert ids == [first.inspection_id, second.inspection_id]


def test_recapture_without_inspection_rejected(env):
    """진행 중인 검사가 없으면 다시 촬영할 수 없다."""
    with pytest.raises(InvalidStateError):
        env["service"].recapture()


# ---------- 직전 확정 수정 ----------

def test_amend_last_changes_result(env):
    """직전 확정을 NG 에서 OK 로 고치면 불량 유형이 지워지고 기록이 한 번 더 쌓인다."""
    service, outbox = env["service"], env["outbox"]
    service.start_inspection("P0001")
    service.confirm(Result.NG, "solder")
    amended = service.amend_last(Result.OK)
    assert amended.human_result is Result.OK
    assert amended.defect_type is None
    last = _records(outbox)[-1]
    assert last.human_result is Result.OK and last.defect_type is None
    assert len(_records(outbox)) == 3


def test_amend_last_invalid_cases(env):
    """확정한 검사가 없거나, 새 검사를 시작한 뒤에는 수정할 수 없다."""
    service = env["service"]
    with pytest.raises(InvalidStateError):
        service.amend_last(Result.OK)
    service.start_inspection("P0001")
    service.confirm(Result.OK)
    service.start_inspection("P0002")
    assert service.last_confirmed is None
    with pytest.raises(InvalidStateError):
        service.amend_last(Result.NG, "solder")


def test_amend_ng_without_type_rejected_and_unchanged(env):
    """수정 요청이 잘못되어도(NG 인데 유형 없음) 원래 확정 내용은 그대로다."""
    service = env["service"]
    service.start_inspection("P0001")
    service.confirm(Result.OK)
    with pytest.raises(ValueError):
        service.amend_last(Result.NG)
    assert service.last_confirmed.human_result is Result.OK


# ---------- 촬영 실패 ----------

def test_missing_face_blocks_capture_by_default(env):
    """5면이 다 안 되면 기본값으로는 촬영하지 않고, 어느 면이 왜 문제인지 알려준다. 이미지도 기록도 남지 않는다."""
    env["capturer"].missing = (3,)
    with pytest.raises(CaptureError, match="면3: 연결 끊김"):
        env["service"].start_inspection("P0001")
    assert env["service"].state is ServiceState.IDLE
    assert env["outbox"].pending_count() == 0
    assert list(env["store"].root.rglob("*.jpg")) == []
    assert env["events"][-1].level == "error"


def test_missing_face_allowed_by_config(tmp_path):
    """allow_missing_faces 가 켜져 있으면 되는 면만 촬영하고 경고를 알린다."""
    events: list[ServiceEvent] = []
    service = InspectionService(
        FakeCapturer(missing=(2, 5)), ImageStore(tmp_path / "i"), Outbox(tmp_path / "o"),
        InspectionConfig(allow_missing_faces=True), AlertConfig(50, 1), on_event=events.append, clock=lambda: CLOCK_TIME,
    )
    insp = service.start_inspection("P0001")
    assert [f.face for f in insp.faces] == [1, 3, 4]
    assert any(e.level == "warning" and "면2" in (e.message or "") for e in events)


def test_no_frames_at_all_blocks_even_if_allowed(tmp_path):
    """면 누락을 허용해도 쓸 수 있는 면이 하나도 없으면 촬영하지 않는다."""
    service = InspectionService(
        FakeCapturer(missing=(1, 2, 3, 4, 5)), ImageStore(tmp_path / "i"), Outbox(tmp_path / "o"),
        InspectionConfig(allow_missing_faces=True), AlertConfig(50, 1), clock=lambda: CLOCK_TIME,
    )
    with pytest.raises(CaptureError, match="면이 없습니다"):
        service.start_inspection("P0001")


def test_image_save_failure_aborts_without_record(env, monkeypatch):
    """이미지 저장이 실패하면 촬영 전체가 실패하고, 기록은 대기열에 쓰지 않는다."""
    store = env["store"]
    original = store.save
    state = {"n": 0}

    def flaky(*args, **kwargs):
        state["n"] += 1
        if state["n"] == 3:
            raise ImageStoreError("디스크 오류 흉내")
        return original(*args, **kwargs)

    monkeypatch.setattr(store, "save", flaky)
    with pytest.raises(CaptureError, match="면 3"):
        env["service"].start_inspection("P0001")
    assert env["service"].state is ServiceState.IDLE
    assert env["outbox"].pending_count() == 0


def test_outbox_failure_at_capture(env, monkeypatch):
    """기록을 대기열에 쓰지 못하면 촬영이 실패로 처리되고 대기 상태로 돌아간다."""
    def boom(_inspection):
        raise OutboxError("쓰기 실패 흉내")

    monkeypatch.setattr(env["outbox"], "put", boom)
    with pytest.raises(CaptureError, match="기록을 저장하지 못했습니다"):
        env["service"].start_inspection("P0001")
    assert env["service"].state is ServiceState.IDLE


def test_outbox_failure_at_confirm_keeps_review_state(env, monkeypatch):
    """확정 기록을 쓰지 못하면 오류를 알리고, 작업자가 다시 시도할 수 있도록 판정 대기 상태를 유지한다. 원본은 오염되지 않는다."""
    service, outbox = env["service"], env["outbox"]
    service.start_inspection("P0001")
    original_put = outbox.put

    def boom(_inspection):
        raise OutboxError("쓰기 실패 흉내")

    monkeypatch.setattr(outbox, "put", boom)
    with pytest.raises(CaptureError):
        service.confirm(Result.OK)
    assert service.state is ServiceState.AWAITING_REVIEW
    assert service.current.human_result is None

    monkeypatch.setattr(outbox, "put", original_put)
    service.confirm(Result.OK)  # 다시 시도하면 성공
    assert service.state is ServiceState.IDLE


def test_unexpected_capturer_error_returns_to_idle(env):
    """카메라 쪽에서 예상하지 못한 오류가 나도 상태가 촬영 중에 갇히지 않는다."""
    def boom():
        raise RuntimeError("카메라 드라이버 오류 흉내")

    env["capturer"].snapshot = boom
    with pytest.raises(CaptureError, match="오류"):
        env["service"].start_inspection("P0001")
    assert env["service"].state is ServiceState.IDLE
    env["capturer"].snapshot = FakeCapturer().snapshot  # 복구 후 다시 촬영 가능
    env["service"].start_inspection("P0002")


# ---------- 디스크 ----------

def test_low_disk_blocks_capture(env, monkeypatch):
    """디스크 여유가 최소 기준보다 적으면 촬영하지 않는다."""
    monkeypatch.setattr(env["store"], "free_gb", lambda: DISK_BLOCK_GB - 0.5)
    with pytest.raises(CaptureError, match="디스크"):
        env["service"].start_inspection("P0001")
    assert env["capturer"].calls == 0


def test_disk_warning_event(env, monkeypatch):
    """여유가 경고 기준보다 적으면 촬영은 하되 경고를 알린다."""
    monkeypatch.setattr(env["store"], "free_gb", lambda: 1.5)
    env["service"]._alert_config = AlertConfig(outbox_warn_count=50, disk_free_warn_gb=10)
    env["service"].start_inspection("P0001")
    warnings = [e for e in env["events"] if e.level == "warning"]
    assert warnings and "디스크" in warnings[0].message


# ---------- 알림 ----------

def test_listener_error_does_not_break_flow(tmp_path):
    """알림을 받는 쪽에서 오류가 나도 검사 흐름은 계속된다."""
    def bad_listener(_event):
        raise RuntimeError("화면 오류 흉내")

    service = InspectionService(
        FakeCapturer(), ImageStore(tmp_path / "i"), Outbox(tmp_path / "o"),
        InspectionConfig(False), AlertConfig(50, 1), on_event=bad_listener, clock=lambda: CLOCK_TIME,
    )
    service.start_inspection("P0001")
    service.confirm(Result.OK)
    assert service.state is ServiceState.IDLE


def test_listener_can_call_service_without_deadlock(tmp_path):
    """알림을 받는 함수가 서비스를 다시 호출해도 멈추지 않는다. (알림은 락 밖에서 보낸다)"""
    holder: dict[str, InspectionService] = {}
    seen_states: list[ServiceState] = []

    def listener(event: ServiceEvent) -> None:
        seen_states.append(holder["svc"].state)
        if event.state is ServiceState.CAPTURING:
            try:
                holder["svc"].cancel()  # 락을 잡는 메서드를 알림 안에서 호출한다. 알림이 락 안에서 불리면 여기서 영원히 멈춘다
            except InvalidStateError:
                pass  # 촬영 중이라 취소할 수 없다는 정상적인 거부

    service = InspectionService(
        FakeCapturer(), ImageStore(tmp_path / "i"), Outbox(tmp_path / "o"),
        InspectionConfig(False), AlertConfig(50, 1), on_event=listener, clock=lambda: CLOCK_TIME,
    )
    holder["svc"] = service
    done = threading.Event()

    def run() -> None:
        service.start_inspection("P0001")
        service.confirm(Result.OK)
        done.set()

    threading.Thread(target=run, daemon=True).start()
    assert done.wait(5), "교착(멈춤) 발생"


# ---------- AI 판정 ----------

class FakeInferencer:
    """정해 둔 판정을 돌려주는 가짜 추론기. fail 이 있으면 그 예외를 낸다."""

    model_version = "fake-v1"

    def __init__(self, raw_by_face: dict[int, float] | None = None, threshold: float = 0.5, fail: Exception | None = None) -> None:
        """raw_by_face 는 면별 원래 점수."""
        self.raw = raw_by_face if raw_by_face is not None else {n: 0.1 for n in range(1, 6)}
        self.threshold = threshold
        self.fail = fail
        self.calls = 0

    def predict(self, images):
        """받은 면 중 점수가 있는 면의 판정을 돌려준다."""
        from vision_inspection.inference.base import FaceVerdict, InferenceResult

        self.calls += 1
        if self.fail:
            raise self.fail
        assert all(isinstance(img, np.ndarray) for img in images.values())
        return InferenceResult(self.model_version, {f: FaceVerdict(f, self.raw[f], self.threshold) for f in images if f in self.raw})


def _service_with_ai(env, inferencer):
    """env 의 부품에 추론기를 붙인 서비스."""
    return InspectionService(
        env["capturer"], env["store"], env["outbox"], InspectionConfig(False), AlertConfig(50, 1),
        on_event=env["events"].append, inferencer=inferencer, clock=lambda: CLOCK_TIME,
    )


def test_ai_ok는_검사와_면_기록에_적힌다(env):
    service = _service_with_ai(env, FakeInferencer())
    insp = service.start_inspection("P1")
    assert insp.ai_result is Result.OK and insp.ai_model == "fake-v1"
    assert insp.ai_score == pytest.approx(0.2)
    assert all(f.ai_result is Result.OK and f.ai_score == pytest.approx(0.2) for f in insp.faces)
    (record,) = _records(env["outbox"])
    assert record.ai_result is Result.OK and record.faces[0].ai_score == pytest.approx(0.2)


def test_한_면이라도_이상이면_AI는_NG_점수는_가장_큰_면(env):
    service = _service_with_ai(env, FakeInferencer({1: 0.1, 2: 0.1, 3: 0.9, 4: 0.1, 5: 0.1}))
    insp = service.start_inspection("P1")
    assert insp.ai_result is Result.NG and insp.ai_score == pytest.approx(1.8)
    by_face = {f.face: f.ai_result for f in insp.faces}
    assert by_face[3] is Result.NG and by_face[1] is Result.OK


def test_ai가_실패해도_촬영은_되고_사람이_판정할_수_있다(env):
    service = _service_with_ai(env, FakeInferencer(fail=RuntimeError("모델 오류")))
    insp = service.start_inspection("P1")
    assert service.state is ServiceState.AWAITING_REVIEW and len(insp.faces) == 5
    assert insp.ai_result is None and insp.ai_score is None and insp.ai_model is None
    warnings = [e for e in env["events"] if e.level == "warning" and "AI" in (e.message or "")]
    assert warnings
    service.confirm(Result.OK)
    assert service.state is ServiceState.IDLE


def test_추론기가_없으면_AI_값은_비어_있다(env):
    insp = env["service"].start_inspection("P1")
    assert insp.ai_result is None and all(f.ai_result is None for f in insp.faces)


def test_다시_촬영하면_AI도_다시_판정한다(env):
    inferencer = FakeInferencer()
    service = _service_with_ai(env, inferencer)
    service.start_inspection("P1")
    insp = service.recapture()
    assert inferencer.calls == 2 and insp.ai_result is Result.OK


def test_일부_면이_빠져도_촬영된_면만_판정한다(tmp_path):
    from vision_inspection.camera.manager import Snapshot  # noqa: F401

    capturer = FakeCapturer(missing=(2,))
    service = InspectionService(
        capturer, ImageStore(tmp_path / "i"), Outbox(tmp_path / "o"), InspectionConfig(True), AlertConfig(50, 1),
        inferencer=FakeInferencer(), clock=lambda: CLOCK_TIME,
    )
    insp = service.start_inspection("P1")
    assert sorted(f.face for f in insp.faces) == [1, 3, 4, 5] and insp.ai_result is Result.OK
