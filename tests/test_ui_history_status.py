"""이력 화면, 상태 화면, 탭 전환 테스트. DB 대신 가짜 조회 담당을 넣어 화면 동작만 확인한다. (offscreen)"""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, timedelta

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
from PySide6.QtWidgets import QApplication

from vision_inspection.domain.history import (
    UNCONFIRMED,
    HistoryError,
    HistoryFilter,
    HistoryRow,
)
from vision_inspection.domain.models import Result
from vision_inspection.domain.usb import UsbError, UsbResult
from vision_inspection.logging_setup import LOG_FILE_NAME, recent_problems
from vision_inspection.ui import ports
from vision_inspection.ui.history_view import HistoryView
from vision_inspection.ui.status_view import StatusView
from vision_inspection.ui.theme import build_stylesheet

TYPES = (("solder", "납땜 불량"), ("other", "기타"))
T0 = datetime(2026, 12, 4, 9, 0, tzinfo=UTC)


@pytest.fixture(scope="module")
def qapp():
    """테스트 전체에서 공유하는 QApplication."""
    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(build_stylesheet())
    return app


def _row(product: str, human: Result | None = None, defect: str | None = None, minutes: int = 0) -> HistoryRow:
    """테스트용 목록 행."""
    return HistoryRow(
        inspection_id=str(uuid.uuid4()), product_id=product, started_at=T0 + timedelta(minutes=minutes),
        ai_result=None, human_result=human, defect_type=defect,
        defect_name={"solder": "납땜 불량", "other": "기타"}.get(defect or ""), note=None, face_count=5,
    )


class FakeHistory:
    """DB 대신 메모리의 행을 돌려주는 가짜. 일부러 실패시킬 수 있다."""

    def __init__(self, rows: list[HistoryRow]) -> None:
        """조회 결과로 돌려줄 행."""
        self.rows = rows
        self.filters: list[HistoryFilter] = []
        self.updates: list[tuple] = []
        self.error: HistoryError | None = None

    def search(self, f: HistoryFilter) -> list[HistoryRow]:
        """조건을 기록하고 (결과 필터만 적용해서) 행을 돌려준다."""
        self.filters.append(f)
        if self.error:
            raise self.error
        if f.result == UNCONFIRMED:
            return [r for r in self.rows if r.human_result is None]
        return [r for r in self.rows if not f.result or (r.human_result and r.human_result.value == f.result)]

    def face_paths(self, inspection_id: str) -> dict[int, str]:
        """면 1~5 경로."""
        return {n: f"x/{inspection_id[:4]}/f{n}.jpg" for n in range(1, 6)}

    def defect_types(self):
        """불량 유형."""
        return TYPES

    def update_review(self, inspection_id, result, defect_type, note) -> None:
        """수정 요청을 기록한다. error 가 있으면 실패한다."""
        if self.error:
            raise self.error
        self.updates.append((inspection_id, result, defect_type, note))


def _loader(_rel: str):
    """항상 작은 회색 이미지를 돌려주는 가짜 읽기 함수."""
    return np.full((40, 60, 3), 128, dtype=np.uint8)


@pytest.fixture
def hist(qapp):
    """(화면, 가짜 DB, 수정 차단 이유 목록). 목록에 문자열을 넣으면 그 이유로 수정이 막힌다."""
    rows = [_row("P-1", Result.OK, minutes=3), _row("P-2", Result.NG, "solder", minutes=2), _row("P-3", None, minutes=1)]
    fake = FakeHistory(rows)
    blockers: list[str] = []
    view = HistoryView(fake, TYPES, _loader, lambda: blockers[0] if blockers else None)
    view.resize(1400, 800)
    view.show()
    yield view, fake, blockers
    view.close()


def test_조회하면_표가_채워지고_건수가_나온다(hist):
    view, _fake, _ = hist
    view.search()
    assert view._table.rowCount() == 3
    assert view._count.text() == "3건"
    assert view._table.item(2, 3).text() == "(미확정)"
    assert view._table.item(1, 4).text() == "납땜 불량"


def test_결과_필터가_조건으로_전달된다(hist):
    view, fake, _ = hist
    view._result.setCurrentIndex(3)  # 미확정
    view.search()
    assert fake.filters[-1].result == UNCONFIRMED
    assert view._table.rowCount() == 1


def test_시작이_끝보다_늦으면_조회하지_않고_알린다(hist):
    view, fake, _ = hist
    view._from.setDate(view._to.date().addDays(1))
    view.search()
    assert fake.filters == []
    assert "늦습니다" in view._message.text()


def test_DB_오류는_메시지로_보이고_표는_그대로다(hist):
    view, fake, _ = hist
    view.search()
    fake.error = HistoryError("DB에서 읽지 못했습니다")
    view.search()
    assert "읽지 못했습니다" in view._message.text()
    assert view._table.rowCount() == 3


def test_행을_고르면_이미지와_현재_판정이_채워진다(hist):
    view, _, _ = hist
    view.search()
    view._table.selectRow(1)
    assert all(tile.has_image for tile in view._tiles.values())
    assert view._edit_result.currentData() == "NG"
    assert view._edit_defect.currentData() == "solder" and view._edit_defect.isEnabled()
    view._edit_result.setCurrentIndex(0)
    assert not view._edit_defect.isEnabled()


def test_선택이_없으면_수정칸이_꺼져_있다(hist):
    view, _, _ = hist
    view.search()
    assert not view._save_button.isEnabled()


def test_저장하면_수정_요청이_가고_다시_조회해서_같은_행을_고른다(hist):
    view, fake, _ = hist
    view.search()
    view._table.selectRow(2)
    target = view._selected().inspection_id
    view._edit_result.setCurrentIndex(1)
    view._edit_defect.setCurrentIndex(1)
    view._edit_note.setText("재확인")
    view._save()
    assert fake.updates == [(target, Result.NG, "other", "재확인")]
    assert "저장했습니다" in view._message.text()
    assert view._selected() is not None and view._selected().inspection_id == target


def test_전송_대기_중에는_수정이_막힌다(hist):
    view, fake, blockers = hist
    blockers.append("아직 DB로 보내지 못한 기록이 2건 있습니다")
    view.search()
    view._table.selectRow(0)
    view._save()
    assert fake.updates == []
    assert "2건" in view._message.text()


def test_저장_실패는_메시지로_알린다(hist):
    view, fake, _ = hist
    view.search()
    view._table.selectRow(0)
    fake.error = HistoryError("DB에 저장하지 못했습니다")
    view._save()
    assert "저장하지 못했습니다" in view._message.text()


def test_이력_이미지_확대와_되돌리기(hist):
    view, _, _ = hist
    view._toggle_zoom(3)
    assert view._tiles[3].isVisible() and not view._tiles[1].isVisible()
    view._toggle_zoom(3)
    assert all(t.isVisible() for t in view._tiles.values())


def _detail(**kwargs) -> ports.DetailedStatus:
    """테스트용 상세 상태. 필요한 값만 덮어쓴다."""
    base = {
        "cameras": tuple(ports.CameraDetail(n, ports.CONNECTED, 0.2) for n in range(1, 6)),
        "db_connected": True, "db_last_success_at": T0, "db_last_error": None, "pending": 0, "failed": 0,
        "image_root": "D:/vision-data/images", "disk_free_gb": 300.0, "disk_label": "D:", "usb_text": "-",
        "recent_problems": (),
    }
    base.update(kwargs)
    return ports.DetailedStatus(**base)


def test_상태_화면은_정상이면_색_없이_값을_보여준다(qapp):
    view = StatusView(lambda: _detail(), outbox_warn_count=50, disk_warn_gb=50)
    view.refresh()
    sections = view.sections
    assert "연결됨" in sections["cameras"].text("cam1") and "0.2초 전" in sections["cameras"].text("cam1")
    assert sections["db"].text("conn") == "연결됨"
    assert sections["db"].text("pending") == "0건"
    assert "D:" in sections["storage"].text("disk")
    assert view.log_text == "없음"


def test_상태_화면은_이상을_알려준다(qapp):
    info = _detail(
        cameras=(ports.CameraDetail(1, ports.DISCONNECTED, None),) + tuple(ports.CameraDetail(n, ports.CONNECTED, 1.0) for n in range(2, 6)),
        db_connected=False, db_last_error="timeout", pending=60, failed=2, disk_free_gb=0.5,
        recent_problems=("2026-12-04 09:00:00,1 WARNING x: 문제",),
    )
    view = StatusView(lambda: info, outbox_warn_count=50, disk_warn_gb=50)
    view.refresh()
    s = view.sections
    assert "끊김" in s["cameras"].text("cam1") and "마지막 화면 -" in s["cameras"].text("cam1")
    assert "끊김" in s["db"].text("conn") and s["db"].text("error") == "timeout"
    assert s["db"]._values["pending"].property("level") == "error"
    assert s["storage"]._values["disk"].property("level") == "error"
    assert "문제" in view.log_text


def test_상태_화면은_정보를_못_읽어도_멈추지_않는다(qapp):
    def broken() -> ports.DetailedStatus:
        raise RuntimeError("실패")

    StatusView(broken, 50, 50).refresh()


def test_최근_오류_줄만_뽑는다(tmp_path):
    log = tmp_path / LOG_FILE_NAME
    log.write_text(
        "2026-12-04 09:00:00,1 INFO    a: 정상\n"
        "2026-12-04 09:00:01,1 WARNING b: 경고 하나\n"
        "Traceback (most recent call last):\n"
        "2026-12-04 09:00:02,1 ERROR   c: 오류 하나\n"
        "2026-12-04 09:00:03,1 WARNING d: 경고 둘\n",
        encoding="utf-8",
    )
    assert recent_problems(tmp_path, limit=2) == [
        "2026-12-04 09:00:02,1 ERROR   c: 오류 하나",
        "2026-12-04 09:00:03,1 WARNING d: 경고 둘",
    ]
    assert recent_problems(tmp_path / "없는폴더") == []


class FakeUsb:
    """USB 담당 가짜. 호출을 기록하고, 정해 둔 결과나 오류를 돌려준다."""

    def __init__(self, text: str = "F: 연결됨") -> None:
        """text 는 상태 글자."""
        self.text = text
        self.calls: list[tuple] = []
        self.outcome: UsbResult | Exception = UsbResult("백업", copied=2)
        self.cancelled = False

    def status_text(self) -> str:
        """상태 글자."""
        return self.text

    def backup(self, progress):
        """백업 호출을 기록하고 결과를 돌려준다."""
        progress("복사 중 1/2")
        self.calls.append(("backup",))
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome

    def export(self, date_from, date_to, progress):
        """내보내기 호출을 기록하고 결과를 돌려준다."""
        self.calls.append(("export", date_from, date_to))
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome

    def cancel(self) -> None:
        """취소 요청 기록."""
        self.cancelled = True


def _wait(app, condition, ms: int = 3000) -> bool:
    """이벤트를 처리하며 조건을 기다린다. (GIL 을 놓기 위해 sleep 을 넣는다)"""
    import time

    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        app.processEvents()
        if condition():
            return True
        time.sleep(0.005)
    return condition()


def _usb_view(qapp, usb):
    """USB 담당을 붙인 상태 화면."""
    view = StatusView(lambda: _detail(usb_text=usb.status_text()), 50, 50, usb)
    view.show()
    view.refresh()
    return view


def test_USB_버튼은_연결되어_있을_때만_켜진다(qapp):
    connected = _usb_view(qapp, FakeUsb("F: 연결됨"))
    assert connected._backup_button.isEnabled() and connected._export_button.isEnabled()
    assert not connected._stop_button.isEnabled()
    missing = _usb_view(qapp, FakeUsb("F: 없음"))
    assert not missing._backup_button.isEnabled() and not missing._export_button.isEnabled()
    assert missing._usb._values["state"].property("level") == "warn"
    unset = _usb_view(qapp, FakeUsb("-"))
    assert not unset._backup_button.isEnabled()


def test_USB_담당이_없으면_버튼이_숨겨진다(qapp):
    view = StatusView(lambda: _detail(), 50, 50)
    view.show()
    assert view._backup_button.isHidden() and view._export_button.isHidden()


def test_백업을_누르면_백그라운드로_실행되고_결과가_보인다(qapp):
    usb = FakeUsb()
    view = _usb_view(qapp, usb)
    view._backup_button.click()
    assert view.usb_running and not view._backup_button.isEnabled()
    assert _wait(qapp, lambda: not view.usb_running)
    assert usb.calls == [("backup",)]
    assert view._usb.text("result").startswith("백업 완료: 복사 2장")
    assert view._backup_button.isEnabled()


def test_내보내기는_선택한_기간을_넘긴다(qapp):
    usb = FakeUsb()
    view = _usb_view(qapp, usb)
    view._from.setDate(view._to.date().addDays(-2))
    view._export_button.click()
    assert _wait(qapp, lambda: not view.usb_running)
    assert usb.calls[0][0] == "export" and (usb.calls[0][2] - usb.calls[0][1]).days == 2


def test_USB_작업_실패는_메시지로_보이고_다시_시작할_수_있다(qapp):
    usb = FakeUsb()
    usb.outcome = UsbError("USB 공간이 부족합니다")
    view = _usb_view(qapp, usb)
    view._backup_button.click()
    assert _wait(qapp, lambda: not view.usb_running)
    assert "공간이 부족" in view._usb.text("result")
    assert view._usb._values["result"].property("level") == "error"
    assert view._backup_button.isEnabled()


def test_일부_실패한_결과는_경고를_함께_보여준다(qapp):
    usb = FakeUsb()
    usb.outcome = UsbResult("백업", copied=1, failed=1, warnings=["f1.jpg: 읽을 수 없음"])
    view = _usb_view(qapp, usb)
    view._backup_button.click()
    assert _wait(qapp, lambda: not view.usb_running)
    text = view._usb.text("result")
    assert "일부 실패" in text and "f1.jpg" in text


def test_중지_버튼은_취소를_요청한다(qapp):
    usb = FakeUsb()
    view = _usb_view(qapp, usb)
    view._running = True  # 실행 중인 것으로 보이게 한다
    view._update_usb_buttons("F: 연결됨")
    assert view._stop_button.isEnabled()
    view._stop_button.click()
    assert usb.cancelled


def test_상태_화면은_재연결_횟수를_보여준다(qapp):
    info = _detail(cameras=(ports.CameraDetail(1, ports.CONNECTED, 0.1, 3), ports.CameraDetail(2, ports.CONNECTED, 0.1)))
    view = StatusView(lambda: info, 50, 50)
    view.refresh()
    assert "재연결 3회" in view.sections["cameras"].text("cam1")
    assert "재연결" not in view.sections["cameras"].text("cam2")  # 샘플 공급원처럼 알 수 없으면 표시하지 않는다


def test_상태_맨_위_요약은_문제가_없으면_모두_정상(qapp):
    view = StatusView(lambda: _detail(), outbox_warn_count=50, disk_warn_gb=50)
    view.refresh()
    assert view.summary_text == "모두 정상"
    assert view._summary.property("level") == "ok"


def test_상태_맨_위_요약은_문제를_한_줄로_알린다(qapp):
    cameras = tuple(ports.CameraDetail(n, ports.CONNECTED if n not in (3, 4) else ports.DISCONNECTED, 0.2) for n in range(1, 6))
    view = StatusView(lambda: _detail(cameras=cameras, db_connected=False, pending=3), outbox_warn_count=50, disk_warn_gb=50)
    view.refresh()
    assert view.summary_text == "확인 필요: 카메라 3, 4 / DB 끊김"
    assert view._summary.property("level") == "warn"  # 대기 3건은 아직 기준(50) 미만이라 경고 수준


def test_상태_요약은_심각한_문제를_빨강으로_보인다(qapp):
    view = StatusView(lambda: _detail(pending=60, failed=2, ai_text="오류: 모델 없음"), outbox_warn_count=50, disk_warn_gb=50)
    view.refresh()
    assert "전송 대기 60건" in view.summary_text and "전송 불가 2건" in view.summary_text and "AI 모델 오류" in view.summary_text
    assert view._summary.property("level") == "error"


def test_상태_요약은_디스크가_모자라면_알린다(qapp):
    view = StatusView(lambda: _detail(disk_free_gb=20.0), outbox_warn_count=50, disk_warn_gb=50)
    view.refresh()
    assert view.summary_text == "확인 필요: 디스크 20 GB 남음"
    assert view._summary.property("level") == "warn"
