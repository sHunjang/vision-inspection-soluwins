"""통합 테스트: 실제 조립(app.build_window)으로 '촬영 → 저장 → DB → 이력 → 수정 → USB 내보내기' 전체 흐름을 한 번에 확인한다.

카메라는 샘플 영상, DB 는 임시 PostgreSQL, USB 는 임시 폴더를 쓴다. (개별 부품은 각자의 테스트가 확인하고, 여기서는 부품들이 서로 맞물리는지를 본다)
"""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import psycopg
import pytest
import yaml
from conftest import APP_PASSWORD, APP_USER
from onnx_helpers import write_face
from PySide6.QtWidgets import QApplication
from test_ui_inspection import pump

import vision_inspection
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


def _build(tmp_path: Path, db: dict, usb: Path | None, ai: dict | None = None):
    """설정을 만들어 창을 조립한다. (창, 정리 함수, 설정)을 돌려준다."""
    samples = tmp_path / "samples"
    write_sample_media(samples, count=2)
    raw = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))
    raw["camera"].update(mode="file", sample_dir=str(samples))
    raw["database"].update(host=db["host"], port=db["port"], name=db["dbname"], user=APP_USER, password=APP_PASSWORD, sslmode="disable")
    raw["storage"].update(image_root=str(tmp_path / "images"), outbox_dir=str(tmp_path / "outbox"))
    raw["usb"] = {"path": str(usb) if usb else ""}
    raw["retry"].update(min_seconds=0.1, max_seconds=0.5)
    if ai is not None:
        raw["ai"] = ai
    raw["logging"].update(dir=str(tmp_path / "logs"))
    config = parse_config(raw)
    window, shutdown = app_mod.build_window(config)
    window.show()
    return window, shutdown, config


def _inspect(app, window, product: str) -> None:
    """제품 ID 로 촬영해서 판정 대기가 될 때까지 진행한다."""
    view = window._view
    pump(app, 800)  # 카메라가 첫 프레임을 만들 시간
    view._product_edit.setText(product)
    view._start()
    assert pump(app, 8000, lambda: view._state is ServiceState.AWAITING_REVIEW)


def test_버전이_정해져_있다():
    assert vision_inspection.__version__ == "0.1.0"


def test_전체_흐름(qapp, pg, tmp_path):
    usb = tmp_path / "usb"
    usb.mkdir()
    window, shutdown, config = _build(tmp_path, pg, usb)
    admin = psycopg.connect(**pg, user="postgres", autocommit=True)
    try:
        # 1) 촬영 -> OK 확정
        _inspect(qapp, window, "E2E-001")
        window._view._on_ok_clicked()
        assert pump(qapp, 5000, lambda: window._view._state is ServiceState.IDLE)

        # 2) 대기열이 비고 DB 에 기록이 들어간다
        def stored():
            """DB 에 들어간 E2E-001 기록: (사람 판정, 이미지 경로 목록)."""
            row = admin.execute("SELECT human_result, inspection_id FROM inspections WHERE product_id = 'E2E-001'").fetchone()
            if row is None:
                return None
            rels = [r[0] for r in admin.execute("SELECT rel_path FROM images WHERE inspection_id = %s ORDER BY face", (row[1],))]
            return row[0], rels

        # 촬영 직후 기록(미확정)이 먼저, 확정 기록이 그 다음에 순서대로 도착한다
        assert pump(qapp, 8000, lambda: (stored() or (None, []))[0] == "OK")
        human, rels = stored()
        assert human == "OK" and len(rels) == 5

        # 3) 이미지 5장이 디스크에 있고, DB 에는 상대 경로만 있다
        assert all((config.storage.image_root / rel).is_file() for rel in rels)
        assert all(not Path(rel).is_absolute() and "\\" not in rel for rel in rels)

        # 4) 이력 화면에서 찾고 이미지를 볼 수 있다
        window.show_page(1)
        history = window._history_view
        history._product.setText("E2E-001")
        history.search()
        assert history._table.rowCount() == 1
        history._table.selectRow(0)
        assert all(tile.has_image for tile in history._tiles.values())

        # 5) 이력에서 NG 로 수정하면 DB 가 바뀐다 (대기열이 비어 있을 때만 허용)
        assert pump(qapp, 5000, lambda: window._status_view._provider().pending == 0)
        history._edit_result.setCurrentIndex(1)
        history._edit_defect.setCurrentIndex(history._edit_defect.findData("solder"))
        history._save()
        row = admin.execute("SELECT human_result, defect_type FROM inspections WHERE product_id = 'E2E-001'").fetchone()
        assert row == ("NG", "solder")

        # 6) USB 내보내기: 이미지와 manifest 가 USB 로 간다
        today = date.today()
        result = window._status_view._usb_port.export(today, today, lambda _t: None)
        # 임시 DB 는 다른 테스트와 공유되어 파일이 없는 다른 기록도 있을 수 있으므로, 이 검사의 5장이 복사되었는지만 본다
        assert result.copied >= 5
        folder = usb / "vision-export" / f"{today:%Y-%m-%d}_{today:%Y-%m-%d}"
        manifest = (folder / "manifest.csv").read_text(encoding="utf-8-sig")
        assert "E2E-001" in manifest and "solder" in manifest
        assert all((folder / "images" / rel).is_file() for rel in rels)

        # 7) 상태 화면과 상태 표시줄이 정상 값을 보여준다
        window.show_page(2)
        window.refresh_status()
        assert window.status_bar.values["usb"].endswith("연결됨")
        assert window._status_view.sections["db"].text("pending") == "0건"
    finally:
        admin.close()
        shutdown()
        window.close()


def test_DB가_끊겨_있어도_검사는_계속되고_기록은_대기열에_쌓인다(qapp, tmp_path):
    window, shutdown, _config = _build(tmp_path, {"host": "127.0.0.1", "port": 1, "dbname": "vision"}, None)
    try:
        _inspect(qapp, window, "E2E-DOWN")
        window._view._on_ok_clicked()
        assert pump(qapp, 5000, lambda: window._view._state is ServiceState.IDLE)
        assert window._view._confirmed_count == 1
        assert pump(qapp, 3000, lambda: window._status_view._provider().pending >= 1)
        info = window._status_view._provider()
        assert info.pending >= 1 and info.usb_text == "-"

        # 이력은 DB 가 필요하므로 오류 문구만 보이고, 판정 수정은 대기열이 있어 막힌다
        window.show_page(1)
        assert "연결 상태" in window._history_view._message.text()
        # 다음 검사도 계속 할 수 있다
        window.show_page(0)
        window._view._product_edit.setText("E2E-DOWN-2")
        window._view._start()
        assert pump(qapp, 8000, lambda: window._view._state is ServiceState.AWAITING_REVIEW)
    finally:
        shutdown()
        window.close()


def _wait_db(app, admin, sql: str, params=(), timeout: int = 8000):
    """DB 에서 조회 결과가 나올 때까지 기다린다."""
    result = {}

    def check() -> bool:
        """결과가 있으면 보관하고 참을 돌려준다."""
        row = admin.execute(sql, params).fetchone()
        result["row"] = row
        return row is not None

    assert pump(app, timeout, check)
    return result["row"]


def test_AI가_NG로_봐도_사람이_OK로_확정하면_둘_다_기록된다(qapp, pg, tmp_path):
    """AI 판정은 참고용이고 최종 결과는 사람이다. 둘이 다른 경우(과검)도 그대로 남아야 나중에 분석할 수 있다."""
    models = tmp_path / "models"
    for face in range(1, 6):
        write_face(models, face, threshold=1e-6, version="poc-1", size=16)  # 어떤 이미지든 기준을 넘는다 -> NG
    window, shutdown, _config = _build(tmp_path, pg, None, {"model_dir": str(models)})
    admin = psycopg.connect(**pg, user="postgres", autocommit=True)
    try:
        _inspect(qapp, window, "E2E-AI")
        view = window._view
        assert view._ai_values["result"].text() == "NG" and float(view._ai_values["score"].text()) > 1
        view._on_ok_clicked()  # 사람이 OK 로 확정
        assert pump(qapp, 5000, lambda: view._state is ServiceState.IDLE)
        row = _wait_db(
            qapp, admin,
            "SELECT ai_result, human_result, ai_model FROM inspections WHERE product_id = 'E2E-AI' AND human_result IS NOT NULL",
        )
        assert row == ("NG", "OK", "poc-1")
        faces = admin.execute(
            "SELECT count(*), count(i.ai_result), count(i.ai_score) FROM images i JOIN inspections n USING (inspection_id) WHERE n.product_id = 'E2E-AI'"
        ).fetchone()
        assert faces == (5, 5, 5)
        window.refresh_status()
        assert "poc-1" in window._status_view._provider().ai_text
    finally:
        admin.close()
        shutdown()
        window.close()


def test_모델이_잘못되어도_앱은_수집을_계속하고_오류를_알린다(qapp, tmp_path):
    models = tmp_path / "models"
    folder = write_face(models, 1)
    (folder / "model.json").write_text("{}", encoding="utf-8")  # version 등이 빠진 잘못된 설정
    window, shutdown, _config = _build(tmp_path, {"host": "127.0.0.1", "port": 1, "dbname": "vision"}, None, {"model_dir": str(models)})
    try:
        assert window._status_view._provider().ai_text.startswith("오류")
        assert "AI 판정을 쓸 수 없습니다" in window._view._message.text()
        _inspect(qapp, window, "E2E-BADMODEL")
        assert window._view._ai_values["result"].text() == "-"  # AI 없이도 촬영과 판정은 된다
        window._view._on_ok_clicked()
        assert pump(qapp, 5000, lambda: window._view._state is ServiceState.IDLE)
    finally:
        shutdown()
        window.close()
