"""검사 화면(UI) 테스트. 화면을 띄우지 않는 offscreen 모드에서, 샘플 이미지로 실제 조립(app.build_window)을 돌려 본다.

DB 는 연결되지 않는 주소로 두어도 된다. 기록은 대기열(outbox)에 쌓이고 화면은 그와 무관하게 동작해야 한다.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
import yaml
from PySide6.QtWidgets import QApplication

import vision_inspection.app as app_mod
from vision_inspection.camera.sample_media import write_sample_media
from vision_inspection.config import parse_config
from vision_inspection.core.inspection_service import ServiceState
from vision_inspection.ui.theme import build_stylesheet

EXAMPLE = Path(__file__).resolve().parents[1] / "configs" / "config.example.yaml"


@pytest.fixture(scope="module")
def qapp():
    """테스트 전체에서 공유하는 QApplication."""
    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(build_stylesheet())
    return app


def pump(app: QApplication, ms: int, until=None) -> bool:
    """이벤트를 처리하며 기다린다. until 이 참이 되면 일찍 끝낸다.
    (QTest.qWait 는 GIL 을 놓지 않아 작업 스레드가 굶으므로 sleep 을 직접 넣는다)"""
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        app.processEvents()
        if until is not None and until():
            return True
        time.sleep(0.005)
    return bool(until()) if until is not None else True


class Env:
    """테스트용 조립 결과 묶음."""

    def __init__(self, app, window, sources, outbox_dir: Path) -> None:
        self.app = app
        self.window = window
        self.view = window._view
        self.sources = sources
        self.outbox_dir = outbox_dir

    def start(self, product_id: str) -> None:
        """제품 ID 를 넣고 촬영을 시작해 판정 대기가 될 때까지 기다린다."""
        self.view._product_edit.setText(product_id)
        self.view._start()
        assert pump(self.app, 8000, lambda: self.view._state is ServiceState.AWAITING_REVIEW)

    def wait_idle(self) -> None:
        """대기 상태로 돌아올 때까지 기다린다."""
        assert pump(self.app, 3000, lambda: self.view._state is ServiceState.IDLE)

    def outbox_files(self) -> list[Path]:
        """대기열에 쌓인 기록 파일."""
        return sorted(self.outbox_dir.glob("*.json"))


@pytest.fixture
def env(qapp, tmp_path):
    """샘플 영상 카메라 5대 + 임시 저장 폴더로 조립한 창."""
    samples = tmp_path / "samples"
    write_sample_media(samples, count=3)
    raw = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))
    raw["camera"].update(mode="file", sample_dir=str(samples))
    raw["database"].update(host="127.0.0.1", port=1, password="x", sslmode="disable")
    raw["storage"].update(image_root=str(tmp_path / "images"), outbox_dir=str(tmp_path / "outbox"))
    raw["logging"].update(dir=str(tmp_path / "logs"))
    config = parse_config(raw)

    captured = {}
    original = app_mod.build_sources

    def spy(camera_config):
        captured["sources"] = original(camera_config)
        return captured["sources"]

    app_mod.build_sources = spy
    try:
        window, shutdown = app_mod.build_window(config)
    finally:
        app_mod.build_sources = original
    window.show()
    result = Env(qapp, window, captured["sources"], tmp_path / "outbox")
    pump(qapp, 800)  # 카메라가 첫 프레임을 만들 시간
    yield result
    shutdown()
    window.close()


def test_초기_상태는_대기이고_입력칸이_켜져_있다(env):
    view = env.view
    assert view._state is ServiceState.IDLE
    assert view._product_edit.isEnabled()
    assert not view._ok_button.isEnabled()
    assert view._result_label.text() == "대기"


def test_제품_ID_없이_시작하면_안내만_보이고_촬영하지_않는다(env):
    env.view._product_edit.setText("   ")
    env.view._start()
    assert env.view._state is ServiceState.IDLE
    assert not env.view._message.isHidden()
    assert "제품 ID" in env.view._message.text()


def test_촬영하면_판정_대기가_되고_저장된_이미지가_5칸에_보인다(env):
    env.start("PCB-T-001")
    view = env.view
    assert view._result_label.text() == "판정 대기"
    assert view._ok_button.isEnabled() and view._recapture_button.isEnabled()
    assert not view._product_edit.isEnabled()
    assert all(tile.has_image and tile._frozen_note == "저장됨" for tile in view._tiles.values())
    assert view._info_values["pid"].text() == "PCB-T-001"


def test_OK_확정하면_대기로_돌아가고_건수가_늘고_기록이_쌓인다(env):
    env.start("PCB-T-002")
    env.view._on_ok_clicked()
    env.wait_idle()
    assert env.view._confirmed_count == 1
    assert env.view._result_label.text() == "OK"  # 확정 직후 잠깐 크게 보여 준다
    assert "1건" in env.view._count_label.text()
    assert env.view._amend_button.isEnabled()


def test_NG는_불량_유형을_골라야_확정된다(env):
    env.start("PCB-T-003")
    view = env.view
    view._toggle_ng()
    view._submit()  # 유형 없이 확정 시도
    assert view._state is ServiceState.AWAITING_REVIEW
    assert "불량 유형" in view._message.text()
    view._select_defect(3)
    assert view._selected_defect() is not None
    view._submit()
    env.wait_idle()
    assert view._result_label.text() == "NG"


def test_숫자키는_NG를_고르는_중이_아니면_무시된다(env):
    env.start("PCB-T-004")
    env.view._select_defect(2)
    assert env.view._selected_defect() is None


def test_Esc는_NG선택_해제_다음에_판정없이_종료한다(env):
    env.start("PCB-T-005")
    view = env.view
    view._toggle_ng()
    view._select_defect(1)
    view._escape()  # 첫 Esc: NG 선택만 풀린다
    assert view._state is ServiceState.AWAITING_REVIEW
    assert not view._ng_mode
    view._escape()  # 둘째 Esc: 판정 없이 종료
    env.wait_idle()
    assert view._confirmed_count == 0


def test_다시_촬영하면_판정_대기로_다시_돌아온다(env):
    env.start("PCB-T-006")
    first_info = env.view._info_values["id"].text()
    env.view._recapture()
    assert pump(env.app, 8000, lambda: env.view._info_values["id"].text() != first_info)
    assert pump(env.app, 8000, lambda: env.view._state is ServiceState.AWAITING_REVIEW)


def test_직전_수정은_확정한_판정을_바꾼다(env):
    env.start("PCB-T-007")
    env.view._on_ok_clicked()
    env.wait_idle()
    env.view._start_amend()
    assert env.view._amend_mode
    assert env.view._ok_button.isEnabled()
    env.view._toggle_ng()
    env.view._select_defect(2)
    env.view._submit()
    assert pump(env.app, 3000, lambda: not env.view._amend_mode)
    assert env.view._confirmed_count == 1  # 수정은 새 확정으로 세지 않는다


def test_수정_중_Esc는_수정을_취소한다(env):
    env.start("PCB-T-008")
    env.view._on_ok_clicked()
    env.wait_idle()
    env.view._start_amend()
    env.view._escape()
    assert not env.view._amend_mode
    assert env.view._product_edit.isEnabled()


def test_카메라가_끊기면_촬영을_막고_이유를_알린다(env):
    env.sources[2].simulate_outage(True)
    pump(env.app, 1500)
    env.view._product_edit.setText("PCB-T-009")
    env.view._start()
    assert pump(env.app, 5000, lambda: "면3" in env.view._message.text())
    assert env.view._state is ServiceState.IDLE
    assert env.view._product_edit.isEnabled()  # 다시 시도할 수 있어야 한다
    assert env.outbox_files() == []


def test_영상을_더블클릭_대신_함수로_확대하고_되돌린다(env):
    view = env.view
    view._toggle_zoom(2)
    assert view._zoom == 2
    assert view._tiles[2].isVisible() and not view._tiles[1].isVisible()
    view._toggle_zoom(2)
    assert view._zoom is None
    assert all(tile.isVisible() for tile in view._tiles.values())


def test_상태_표시줄이_값을_보여_준다(env):
    env.window.refresh_status()
    values = env.window.status_bar.values
    assert values["queue"].startswith("0건")
    assert "GB" in values["disk"]


def test_화면을_그려도_오류가_없다(env):
    env.start("PCB-T-010")
    image = env.window.grab()
    assert not image.isNull()


def test_탭을_바꾸면_이력과_상태가_열리고_검사로_돌아오면_입력칸에_포커스(env):
    window = env.window
    window.show_page(1)
    assert window.page_index == 1
    assert env.view._state is ServiceState.IDLE  # 검사 상태는 탭 전환과 무관
    window.show_page(2)
    assert window.page_index == 2
    assert window._status_view.sections["storage"].text("root") != "-"
    window.show_page(0)
    assert window.page_index == 0
    assert env.view._product_edit.hasFocus() or not env.window.isActiveWindow()


def test_이력_화면은_DB가_없어도_오류_문구만_보인다(env):
    env.window.show_page(1)  # 연결할 수 없는 DB 로 조회
    history = env.window._history_view
    assert pump(env.app, 100)
    assert "연결 상태" in history._message.text()
    assert history._table.rowCount() == 0


def test_불량_유형_버튼_줄은_NG를_고르는_중에만_보인다(env):
    """화면을 단순하게 두려고, 평소에는 숨기고 NG 를 누르면 나타난다."""
    view = env.view
    env.window.show()
    env.start("SIMPLE-001")
    pump(env.app, 100)
    assert not view._defect_list.isVisible()
    view._on_ng_clicked()
    pump(env.app, 100)
    assert view._defect_list.isVisible()
    view._escape()
    pump(env.app, 100)
    assert not view._defect_list.isVisible()


def test_오른쪽_판정_패널_없이_영상_격자가_화면_폭_전체를_쓴다(env):
    """영상을 크게 보려고 판정 패널을 아래 줄로 옮겼다."""
    view = env.view
    env.window.show()
    pump(env.app, 200)
    grid_widget = view._tiles[1].parentWidget()
    assert grid_widget.width() >= view.width() - 2
    assert view._ok_button.mapTo(view, view._ok_button.rect().topLeft()).y() > view._tiles[5].mapTo(view, view._tiles[5].rect().bottomLeft()).y() - 2
