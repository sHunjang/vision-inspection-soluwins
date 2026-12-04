"""storage/sender.py 테스트: 순서, 재시도, 영구 오류 분리, 스레드 동작. (DB 없이 가짜 저장소 사용)"""

from __future__ import annotations

import time

import pytest
from fakes import FakeRepository, make_inspection

from vision_inspection.config import RetryConfig
from vision_inspection.storage.outbox import Outbox
from vision_inspection.storage.repository import PermanentDbError, TransientDbError
from vision_inspection.storage.sender import OutboxSender, SenderStatus, Step

RETRY = RetryConfig(min_seconds=0.01, max_seconds=0.04)


@pytest.fixture
def parts(tmp_path):
    """대기열, 가짜 저장소, 전송 담당을 한 벌로 만든다."""
    outbox = Outbox(tmp_path)
    repo = FakeRepository()
    sender = OutboxSender(outbox, repo, RETRY, idle_poll_seconds=0.02)
    return outbox, repo, sender


def _wait_until(condition, timeout=5.0):
    """조건이 참이 될 때까지 기다린다. 시간 안에 안 되면 False."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.01)
    return False


# ---------- process_once: 스레드 없이 한 건씩 ----------

def test_idle_when_empty(parts):
    """보낼 기록이 없으면 IDLE."""
    _, _, sender = parts
    assert sender.process_once() is Step.IDLE


def test_send_success_removes_record(parts):
    """전송에 성공하면 대기열에서 지워지고 상태가 '연결됨'이 된다."""
    outbox, repo, sender = parts
    insp = make_inspection()
    outbox.put(insp)
    assert sender.process_once() is Step.SENT
    assert outbox.pending_count() == 0
    assert repo.sent == [insp]
    status = sender.status
    assert status.connected is True
    assert status.last_success_at is not None
    assert status.last_error is None


def test_sent_in_order(parts):
    """만든 순서대로 보낸다."""
    outbox, repo, sender = parts
    for i in range(5):
        outbox.put(make_inspection(product_id=f"P{i}"))
    while sender.process_once() is Step.SENT:
        pass
    assert [i.product_id for i in repo.sent] == [f"P{i}" for i in range(5)]


def test_transient_error_keeps_record_and_retries(parts):
    """연결 오류가 나면 기록은 남고, 나중에 성공하면 그때 한 번만 전송된다."""
    outbox, repo, sender = parts
    insp = make_inspection()
    outbox.put(insp)
    repo.fail_with(TransientDbError("연결 안 됨"), times=2)

    assert sender.process_once() is Step.BLOCKED
    assert sender.process_once() is Step.BLOCKED
    assert outbox.pending_count() == 1
    assert sender.status.connected is False
    assert "연결 안 됨" in sender.status.last_error

    assert sender.process_once() is Step.SENT
    assert repo.sent == [insp]
    assert sender.status.connected is True
    assert outbox.pending_count() == 0


def test_blocked_record_holds_back_later_ones(parts):
    """앞 기록이 막히면 뒤 기록을 먼저 보내지 않는다. (순서가 뒤집혀 오래된 상태가 최신 상태를 덮는 것 방지)"""
    outbox, repo, sender = parts
    outbox.put(make_inspection(product_id="FIRST"))
    outbox.put(make_inspection(product_id="SECOND"))
    repo.fail_with(TransientDbError("끊김"))
    assert sender.process_once() is Step.BLOCKED
    assert repo.sent == []
    while sender.process_once() is Step.SENT:
        pass
    assert [i.product_id for i in repo.sent] == ["FIRST", "SECOND"]


def test_permanent_error_quarantined_and_rest_continue(parts):
    """DB가 거부한 기록은 보관 폴더로 옮기고, 뒤 기록은 계속 보낸다."""
    outbox, repo, sender = parts
    outbox.put(make_inspection(product_id="BAD"))
    outbox.put(make_inspection(product_id="GOOD"))
    repo.fail_with(PermanentDbError("규칙 위반"))

    assert sender.process_once() is Step.QUARANTINED
    assert sender.process_once() is Step.SENT
    assert [i.product_id for i in repo.sent] == ["GOOD"]
    assert outbox.failed_count() == 1
    assert sender.status.failed == 1
    assert outbox.pending_count() == 0


def test_corrupt_file_quarantined(parts):
    """깨진 대기열 파일은 보관 폴더로 옮기고 다음으로 넘어간다."""
    outbox, repo, sender = parts
    (outbox.directory / "00000000000000000001_bad.json").write_text("{깨짐", encoding="utf-8")
    outbox.put(make_inspection(product_id="GOOD"))
    assert sender.process_once() is Step.QUARANTINED
    assert sender.process_once() is Step.SENT
    assert [i.product_id for i in repo.sent] == ["GOOD"]
    assert outbox.failed_count() == 1


def test_unexpected_error_keeps_record(parts):
    """예상하지 못한 오류가 나도 기록을 잃지 않고 나중에 다시 시도한다."""
    outbox, repo, sender = parts
    outbox.put(make_inspection())
    repo.fail_with(RuntimeError("버그 흉내"))
    assert sender.process_once() is Step.BLOCKED
    assert outbox.pending_count() == 1
    assert outbox.failed_count() == 0
    assert sender.process_once() is Step.SENT


def test_status_callback_and_callback_errors_isolated(tmp_path):
    """상태가 바뀔 때 알림이 가고, 알림 함수가 오류를 내도 전송은 계속된다."""
    outbox = Outbox(tmp_path)
    repo = FakeRepository()
    seen: list[SenderStatus] = []

    def on_status(status: SenderStatus) -> None:
        seen.append(status)
        raise RuntimeError("화면 쪽 오류 흉내")

    sender = OutboxSender(outbox, repo, RETRY, on_status=on_status)
    outbox.put(make_inspection())
    assert sender.process_once() is Step.SENT
    assert len(seen) >= 1
    assert seen[-1].connected is True


def test_status_published_once_per_outage(tmp_path):
    """같은 오류가 반복되는 동안 상태 알림이 계속 쏟아지지 않는다."""
    outbox = Outbox(tmp_path)
    repo = FakeRepository()
    repo.fail_forever(TransientDbError("끊김"))
    seen: list[SenderStatus] = []
    sender = OutboxSender(outbox, repo, RETRY, on_status=seen.append)
    outbox.put(make_inspection())
    for _ in range(5):
        sender.process_once()
    assert len(seen) == 1
    assert seen[0].connected is False


# ---------- 스레드 ----------

def test_thread_sends_and_recovers_from_outage(parts):
    """스레드가 연결 오류를 이겨내고 모든 기록을 순서대로 한 번씩 보낸다."""
    outbox, repo, sender = parts
    repo.fail_with(TransientDbError("끊김"), times=4)
    sender.start()
    try:
        for i in range(3):
            outbox.put(make_inspection(product_id=f"P{i}"))
        sender.notify()
        assert _wait_until(lambda: len(repo.sent) == 3), "시간 안에 전송되지 않음"
    finally:
        sender.stop()
    assert [i.product_id for i in repo.sent] == ["P0", "P1", "P2"]
    assert outbox.pending_count() == 0


def test_thread_picks_up_records_without_notify(parts):
    """notify() 를 부르지 않아도 주기적으로 확인해서 새 기록을 보낸다."""
    outbox, repo, sender = parts
    sender.start()
    try:
        outbox.put(make_inspection())
        assert _wait_until(lambda: len(repo.sent) == 1)
    finally:
        sender.stop()


def test_backoff_prevents_busy_loop(tmp_path):
    """계속 실패해도 쉬지 않고 두드리지 않는다. (간격이 늘어난다)"""
    outbox = Outbox(tmp_path)
    repo = FakeRepository()
    repo.fail_forever(TransientDbError("끊김"))
    sender = OutboxSender(outbox, repo, RetryConfig(min_seconds=0.02, max_seconds=0.08))
    outbox.put(make_inspection())
    sender.start()
    time.sleep(0.5)
    sender.stop()
    assert 2 <= repo.calls <= 40


def test_stop_is_prompt_and_keeps_pending(parts):
    """멈추라고 하면 오래 기다리지 않고 끝나며, 남은 기록은 대기열에 그대로 있다."""
    outbox, repo, sender = parts
    repo.fail_forever(TransientDbError("끊김"))
    outbox.put(make_inspection())
    sender.start()
    time.sleep(0.05)
    started = time.monotonic()
    sender.stop()
    assert time.monotonic() - started < 2.0
    assert outbox.pending_count() == 1


def test_stop_without_start_and_double_start(parts):
    """시작하지 않고 멈춰도 오류가 없고, 두 번 시작해도 스레드는 하나다."""
    _, _, sender = parts
    sender.stop()
    sender.start()
    first = sender._thread
    sender.start()
    assert sender._thread is first
    sender.stop()
