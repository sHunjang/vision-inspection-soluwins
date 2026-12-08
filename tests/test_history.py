"""이력 조회 로직 시험."""
from datetime import date

from vision_inspection.history import face_images, load_history
from vision_inspection.records import write_record


def make(tmp_path):
    cap = tmp_path / "cap"
    for name, prod, human, ai in [
        ("20260101_090000", "제품A", "OK", "OK"),
        ("20260102_100000", "제품B", "NG", "NG"),
        ("20260103_110000", "제품A", "OK", "NG"),   # AI 와 다름
        ("20260110_120000", "제품A", "OK", None),
    ]:
        write_record(cap / name, prod, human, ["납땜 이상"] if human == "NG" else [], {}, ai)
    return cap


def test_date_range_and_order(tmp_path):
    rows = load_history(make(tmp_path), date(2026, 1, 1), date(2026, 1, 3))
    assert [r["time"] for r in rows] == [
        "2026-01-03 11:00:00", "2026-01-02 10:00:00", "2026-01-01 09:00:00"]


def test_filters(tmp_path):
    cap = make(tmp_path)
    full = (date(2026, 1, 1), date(2026, 1, 31))
    assert len(load_history(cap, *full, product="제품b")) == 1
    assert [r["human"] for r in load_history(cap, *full, human="NG")] == ["NG"]
    mism = load_history(cap, *full, mismatch_only=True)
    assert len(mism) == 1 and mism[0]["ai"] == "NG" and mism[0]["human"] == "OK"


def test_limit_and_broken_file(tmp_path):
    cap = make(tmp_path)
    bad = cap / "20260105_090000"
    bad.mkdir()
    (bad / "result.json").write_text("{깨진", encoding="utf-8")
    full = (date(2026, 1, 1), date(2026, 1, 31))
    assert len(load_history(cap, *full)) == 4      # 깨진 것은 건너뜀
    assert len(load_history(cap, *full, limit=2)) == 2
    assert load_history(tmp_path / "none", *full) == []


def test_face_images_prefers_heatmap(tmp_path):
    (tmp_path / "front.jpg").write_bytes(b"x")
    (tmp_path / "front_heatmap.jpg").write_bytes(b"x")
    (tmp_path / "top.jpg").write_bytes(b"x")
    got = face_images(tmp_path, ("front", "back", "top"))
    assert got["front"][1] is True and got["top"][1] is False and "back" not in got


def test_history_tab_lists_and_shows_photos(tmp_path):
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import cv2
    import numpy as np
    from PySide6.QtCore import QDate
    from PySide6.QtWidgets import QApplication

    from vision_inspection.history_tab import HistoryTab

    app = QApplication.instance() or QApplication([])
    cap = tmp_path / "cap"
    today = date.today().strftime("%Y%m%d")
    write_record(cap / f"{today}_090000", "제품A", "NG", ["납땜 이상"], {"back": "연결 안 됨"}, "OK")
    write_record(cap / f"{today}_100000", "제품B", "OK", [], {}, "OK")
    (cap / f"{today}_090000" / "front.jpg").write_bytes(
        cv2.imencode(".jpg", np.full((40, 60, 3), 90, np.uint8))[1].tobytes())
    tab = HistoryTab(cap)
    tab.end.setDate(QDate.currentDate())
    tab.refresh()
    assert tab.table.rowCount() == 2 and tab.count.text().startswith("2건")
    assert tab.table.item(0, 1).text() == "제품B"          # 최근 것이 위
    tab.table.selectRow(1)
    app.processEvents()
    assert "제품A" in tab.detail_title.text() and "AI OK → 사람 NG" in tab.detail_title.text()
    assert not tab.thumbs["front"].pixmap().isNull()       # 사진이 있는 면
    assert tab.thumbs["top"].pixmap().isNull()             # 사진이 없는 면
    tab.product.setText("제품b")
    tab.refresh()
    assert tab.table.rowCount() == 1


def test_history_tab_keeps_selection_after_search(tmp_path):
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QDate
    from PySide6.QtWidgets import QApplication

    from vision_inspection.history_tab import HistoryTab

    app = QApplication.instance() or QApplication([])
    cap = tmp_path / "cap"
    today = date.today().strftime("%Y%m%d")
    for t, prod in [("090000", "제품A"), ("100000", "제품B"), ("110000", "제품A")]:
        write_record(cap / f"{today}_{t}", prod, "OK", [], {}, "OK")
    tab = HistoryTab(cap)
    tab.end.setDate(QDate.currentDate())
    tab.refresh()
    tab.table.selectRow(1)  # 10시 제품B
    app.processEvents()
    tab.refresh()           # 같은 조건으로 다시 조회
    assert tab.table.item(tab.table.currentRow(), 1).text() == "제품B"
    assert "제품B" in tab.detail_title.text()
    tab.product.setText("제품A")   # 선택한 기록이 조건에서 빠지면 선택이 풀린다
    tab.refresh()
    assert not tab.table.selectedItems()
    assert "선택하면" in tab.detail_title.text()
    tab.product.setText("제품b")   # 다시 포함되어도 풀렸던 선택은 되살리지 않는다
    tab.refresh()
    assert tab.table.rowCount() == 1 and not tab.table.selectedItems()


def test_export_csv_and_stats(tmp_path):
    from vision_inspection.history import defect_stats, export_csv

    cap = tmp_path / "cap"
    write_record(cap / "20260101_090000", "제품A", "NG", ["납땜 이상", "기판 이상"], {}, "NG")
    write_record(cap / "20260101_100000", "제품A", "NG", ["납땜 이상"], {"back": "x"}, "OK")
    write_record(cap / "20260101_110000", "제품B", "OK", [], {}, "OK")
    rows = load_history(cap, date(2026, 1, 1), date(2026, 1, 1))
    out = tmp_path / "out.csv"
    assert export_csv(rows, out) == 3
    raw = out.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")             # 엑셀용 BOM
    text = raw.decode("utf-8-sig")
    assert "검사 시각" in text and "납땜 이상; 기판 이상" in text
    assert defect_stats(rows) == [("납땜 이상", 2), ("기판 이상", 1)]


def test_tab_shows_stats_and_exports(tmp_path):
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QDate
    from PySide6.QtWidgets import QApplication

    from vision_inspection.history_tab import HistoryTab

    QApplication.instance() or QApplication([])
    cap = tmp_path / "cap"
    today = date.today().strftime("%Y%m%d")
    write_record(cap / f"{today}_090000", "제품A", "NG", ["납땜 이상"], {}, "NG")
    write_record(cap / f"{today}_100000", "제품A", "NG", ["납땜 이상"], {}, "NG")
    tab = HistoryTab(cap)
    tab.end.setDate(QDate.currentDate())
    tab.refresh()
    assert "납땜 이상 2건" in tab.stats.text()
    assert tab.export_to(tmp_path / "x.csv") == 2
