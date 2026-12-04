"""storage/outbox.py 테스트: 대기열 쓰기, 순서, 보관, 오류."""

from __future__ import annotations

import threading
from datetime import datetime

import pytest
from fakes import NOW, make_inspection

from vision_inspection.domain.models import Inspection, Result
from vision_inspection.storage.outbox import Outbox, OutboxError
from vision_inspection.storage.records import RecordError


def test_put_and_read(tmp_path):
    """넣은 기록을 그대로 읽을 수 있다."""
    outbox = Outbox(tmp_path)
    insp = make_inspection()
    path = outbox.put(insp)
    assert path.is_file()
    assert outbox.read(path) == insp


def test_pending_in_put_order(tmp_path):
    """오래된 것부터 순서대로 나온다."""
    outbox = Outbox(tmp_path)
    inspections = [make_inspection(product_id=f"P{i}") for i in range(10)]
    for insp in inspections:
        outbox.put(insp)
    assert [outbox.read(p).product_id for p in outbox.pending()] == [f"P{i}" for i in range(10)]


def test_order_kept_even_if_clock_goes_backwards(tmp_path, monkeypatch):
    """시계가 뒤로 가도(시간 동기화 등) 기록 순서가 뒤집히지 않는다."""
    times = iter([5_000_000_000, 4_000_000_000, 3_000_000_000])
    monkeypatch.setattr("vision_inspection.storage.outbox.time.time_ns", lambda: next(times))
    outbox = Outbox(tmp_path)
    for i in range(3):
        outbox.put(make_inspection(product_id=f"P{i}"))
    assert [outbox.read(p).product_id for p in outbox.pending()] == ["P0", "P1", "P2"]


def test_same_inspection_twice_makes_two_files(tmp_path):
    """같은 검사를 두 번 넣으면(촬영 직후, 확정 후) 파일이 두 개다."""
    outbox = Outbox(tmp_path)
    insp = make_inspection()
    outbox.put(insp)
    insp.confirm(Result.OK, NOW)
    outbox.put(insp)
    first, second = (outbox.read(p) for p in outbox.pending())
    assert first.human_result is None
    assert second.human_result is not None


def test_remove(tmp_path):
    """지운 기록은 목록에서 사라지고, 두 번 지워도 오류가 없다."""
    outbox = Outbox(tmp_path)
    path = outbox.put(make_inspection())
    outbox.remove(path)
    outbox.remove(path)
    assert outbox.pending_count() == 0


def test_quarantine_keeps_file_and_reason(tmp_path):
    """보관 폴더로 옮긴 기록은 대기 목록에서 빠지고, 이유가 옆에 적힌다."""
    outbox = Outbox(tmp_path)
    path = outbox.put(make_inspection())
    moved = outbox.quarantine(path, "테스트 이유")
    assert outbox.pending_count() == 0
    assert outbox.failed_count() == 1
    assert moved.is_file()
    assert "테스트 이유" in moved.with_name(moved.name + ".reason.txt").read_text(encoding="utf-8")


def test_corrupt_file_raises_record_error(tmp_path):
    """깨진 파일은 RecordError 로 알린다."""
    outbox = Outbox(tmp_path)
    bad = tmp_path / "00000000000000000001_x.json"
    bad.write_text("{깨진 json", encoding="utf-8")
    with pytest.raises(RecordError):
        outbox.read(bad)


def test_naive_datetime_not_written(tmp_path):
    """시간대 없는 시각의 기록은 거부되고 파일이 남지 않는다."""
    outbox = Outbox(tmp_path)
    with pytest.raises(RecordError):
        outbox.put(Inspection(product_id="P1", started_at=datetime(2026, 12, 4, 9, 0)))
    assert outbox.pending_count() == 0
    assert list(tmp_path.glob("*.tmp")) == []


def test_stale_temp_files_cleaned_on_start(tmp_path):
    """이전 실행에서 전원이 꺼져 남은 임시 파일은 시작할 때 지운다."""
    (tmp_path / "00000000000000000001_x.json.tmp").write_text("반쪽", encoding="utf-8")
    Outbox(tmp_path)
    assert list(tmp_path.glob("*.tmp")) == []


def test_pending_survives_restart(tmp_path):
    """프로그램을 다시 시작해도 대기 중인 기록이 남아 있다."""
    Outbox(tmp_path).put(make_inspection())
    assert Outbox(tmp_path).pending_count() == 1


def test_write_failure_leaves_nothing(tmp_path, monkeypatch):
    """쓰기에 실패하면 OutboxError 가 나고 반쪽 파일이 남지 않는다."""
    outbox = Outbox(tmp_path)

    def boom(*_a, **_k):
        raise OSError("디스크 오류 흉내")

    monkeypatch.setattr("vision_inspection.storage.outbox.os.replace", boom)
    with pytest.raises(OutboxError):
        outbox.put(make_inspection())
    assert list(tmp_path.glob("*.tmp")) == []
    assert outbox.pending_count() == 0


def test_concurrent_puts_do_not_collide(tmp_path):
    """여러 스레드가 동시에 넣어도 파일이 섞이거나 사라지지 않는다."""
    outbox = Outbox(tmp_path)
    errors: list[Exception] = []

    def worker(i: int) -> None:
        try:
            for j in range(5):
                outbox.put(make_inspection(product_id=f"T{i}-{j}"))
        except Exception as exc:  # noqa: BLE001  테스트에서 스레드 안의 오류를 모아 확인하기 위함
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert outbox.pending_count() == 40
    assert len({outbox.read(p).product_id for p in outbox.pending()}) == 40
