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
