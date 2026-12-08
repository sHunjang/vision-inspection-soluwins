"""모델 코드, 모델 목록, 기록에 모델 정보 남기기 시험."""
import json

import numpy as np

from tests.test_judge import make_model
from vision_inspection.judge import ProductJudge, model_version
from vision_inspection.model_list import list_models
from vision_inspection.records import read_record, write_record


def test_model_version_changes_with_file(tmp_path):
    a = tmp_path / "a.bin"
    a.write_bytes(b"hello" * 1000)
    v1 = model_version(a)
    assert len(v1) == 8 and model_version(a) == v1
    a.write_bytes(b"hellO" * 1000)
    assert model_version(a) != v1


def test_list_models_and_missing_threshold(tmp_path):
    make_model(tmp_path / "제품A" / "top", threshold=5.0)
    make_model(tmp_path / "제품A" / "front", threshold=3.0)
    make_model(tmp_path / "제품B" / "front")
    (tmp_path / "제품B" / "front" / "threshold.json").unlink()   # 임계값 없는 모델
    rows = list_models(tmp_path)
    assert [(r["product"], r["face"]) for r in rows] == [
        ("제품A", "front"), ("제품A", "top"), ("제품B", "front")]   # 면 순서: 앞, ..., 위
    assert rows[0]["threshold"] == 3.0 and rows[2]["threshold"] is None
    assert len(rows[0]["version"]) == 8
    assert list_models(tmp_path / "none") == []


def test_judge_result_carries_version_and_record_keeps_it(tmp_path):
    make_model(tmp_path / "m" / "A" / "front", threshold=0.5)
    r = ProductJudge(tmp_path / "m").judge("A", {"front": np.zeros((20, 20, 3), np.uint8)})["front"]
    assert len(r.model_version) == 8
    write_record(tmp_path / "rec", "A", "OK", [], {}, "OK", {"front": r.score},
                 {"front": {"version": r.model_version, "threshold": r.threshold}})
    rec = read_record(tmp_path / "rec")
    assert rec["ai_models"]["front"]["version"] == r.model_version
    assert json.dumps(rec)  # 저장 형식이 json 으로 직렬화 가능
