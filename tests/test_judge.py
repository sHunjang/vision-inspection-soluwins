"""AI 판정 모듈 시험. 진짜 모델 대신 '밝기 평균을 점수로 내는' 작은 ONNX 를 만들어 쓴다."""
import json

import numpy as np
import onnx
import pytest
from onnx import TensorProto, helper

from vision_inspection.judge import FaceResult, ProductJudge, choose_threshold, overall


def make_model(folder, threshold=0.5):
    """입력 평균을 점수로 돌려주는 모델과 임계값 파일을 만든다."""
    folder.mkdir(parents=True)
    x = helper.make_tensor_value_info("input", TensorProto.FLOAT, [1, 3, None, None])
    y = helper.make_tensor_value_info("pred_score", TensorProto.FLOAT, [1, 1])
    shape = helper.make_tensor("shape", TensorProto.INT64, [2], [1, 1])
    nodes = [
        helper.make_node("ReduceMean", ["input"], ["m"], keepdims=0),
        helper.make_node("Reshape", ["m", "shape"], ["pred_score"]),
    ]
    graph = helper.make_graph(nodes, "g", [x], [y], initializer=[shape])
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 18)])
    model.ir_version = 9
    onnx.save(model, str(folder / "model.onnx"))
    (folder / "threshold.json").write_text(json.dumps({"threshold": threshold}))


def test_dark_ok_bright_ng(tmp_path):
    make_model(tmp_path / "A" / "front", threshold=0.5)
    pj = ProductJudge(tmp_path)
    dark = np.zeros((40, 60, 3), np.uint8)
    bright = np.full((40, 60, 3), 255, np.uint8)
    assert pj.judge("A", {"front": dark})["front"].result == "OK"
    assert pj.judge("A", {"front": bright})["front"].result == "NG"


def test_face_without_model_is_skipped(tmp_path):
    make_model(tmp_path / "A" / "front")
    out = ProductJudge(tmp_path).judge("A", {"front": np.zeros((9, 9, 3), np.uint8),
                                             "top": np.zeros((9, 9, 3), np.uint8)})
    assert list(out) == ["front"]


def test_overall():
    ok, ng = FaceResult(1, "OK", 0), FaceResult(9, "NG", 0)
    assert overall({}) is None
    assert overall({"a": ok, "b": ok}) == "OK"
    assert overall({"a": ok, "b": ng}) == "NG"


def test_choose_threshold():
    assert choose_threshold([1, 2, 3]) == pytest.approx(3.9)
    assert choose_threshold([1, 2, 3], [5, 7]) == 4.0
    assert choose_threshold([1, 2, 6], [5, 7]) == pytest.approx(6.6)  # 겹치면 정상 최고점 위로


def test_old_products_are_dropped_from_memory(tmp_path):
    """제품이 여러 개 섞여 들어와도 메모리에는 최근 MAX_PRODUCTS 개 제품의 모델만 남는다."""
    from vision_inspection.judge import MAX_PRODUCTS
    pj = ProductJudge(tmp_path)
    img = {"front": np.zeros((9, 9, 3), np.uint8)}
    names = [f"P{i}" for i in range(MAX_PRODUCTS + 2)]
    for n in names:
        pj.judge(n, img)
    kept = {k[0] for k in pj._cache}
    assert kept == set(names[-MAX_PRODUCTS:])
    pj.judge(names[-MAX_PRODUCTS], img)  # 다시 쓰면 가장 최근으로 올라가 밀려나지 않는다
    pj.judge("NEW", img)
    assert names[-MAX_PRODUCTS] in {k[0] for k in pj._cache}


def test_preload_loads_only_existing_faces(tmp_path):
    """미리 읽기는 모델 폴더가 있는 면만 읽고, 읽은 모델은 캐시에 남는다."""
    make_model(tmp_path / "A" / "front")
    pj = ProductJudge(tmp_path)
    assert pj.preload("A", ("front", "back")) == 1
    assert ("A", "front") in pj._cache and ("A", "back") not in pj._cache
