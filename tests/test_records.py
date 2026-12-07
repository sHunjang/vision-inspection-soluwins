"""기록 파일 시험."""
import json

import pytest

from vision_inspection.records import write_record


def test_ng_record_keeps_defect_types(tmp_path):
    p = write_record(tmp_path, "제품A", "NG", ["납땜 이상"], {"back": "연결 안 됨"})
    d = json.loads(p.read_text(encoding="utf-8"))
    assert d["human_result"] == "NG" and d["defect_types"] == ["납땜 이상"]
    assert d["camera_errors"] == {"back": "연결 안 됨"}


def test_ok_record_drops_defect_types(tmp_path):
    p = write_record(tmp_path, "제품A", "OK", ["납땜 이상"], {})
    assert json.loads(p.read_text(encoding="utf-8"))["defect_types"] == []


def test_bad_result_rejected(tmp_path):
    with pytest.raises(ValueError):
        write_record(tmp_path, "제품A", "MAYBE", [], {})


def test_today_summary_counts(tmp_path):
    from vision_inspection.records import today_summary

    for name, human, ai in [("20260101_090000", "OK", "OK"), ("20260101_091500", "NG", "OK"),
                            ("20260101_093000", "OK", None), ("20260102_080000", "OK", "OK")]:
        write_record(tmp_path / name, "제품A", human, ["납땜 이상"] if human == "NG" else [], {}, ai)
    s = today_summary(tmp_path, day="20260101")
    assert (s["total"], s["ok"], s["ng"], s["mismatch"]) == (3, 2, 1, 1)
    assert s["recent"][0]["time"] == "09:30"  # 가장 최근이 맨 앞


def test_today_summary_empty_and_broken(tmp_path):
    from vision_inspection.records import today_summary

    assert today_summary(tmp_path / "none", day="20260101")["total"] == 0
    bad = tmp_path / "20260101_090000"
    bad.mkdir()
    (bad / "result.json").write_text("{깨진", encoding="utf-8")
    assert today_summary(tmp_path, day="20260101")["total"] == 0


def test_month_summary(tmp_path):
    from vision_inspection.records import month_summary

    for name, human in [("20260101_090000", "OK"), ("20260115_091500", "NG"), ("20260201_080000", "OK")]:
        write_record(tmp_path / name, "제품A", human, ["납땜 이상"] if human == "NG" else [], {}, None)
    s = month_summary(tmp_path, month="202601")
    assert (s["total"], s["ok"], s["ng"]) == (2, 1, 1)
