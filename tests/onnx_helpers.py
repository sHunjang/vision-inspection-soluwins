"""테스트용 가짜 ONNX 모델과 모델 폴더를 만드는 도우미. (실제 학습 없이 점수를 우리가 정할 수 있다)"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import onnx
from onnx import TensorProto, helper


def _save(nodes, inputs, outputs, path: Path, initializers=()) -> None:
    """그래프를 ONNX 파일로 저장한다."""
    graph = helper.make_graph(nodes, "test", inputs, outputs, initializer=list(initializers))
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 13)])
    model.ir_version = 8
    onnx.checker.check_model(model)
    path.parent.mkdir(parents=True, exist_ok=True)
    onnx.save(model, str(path))


def write_model(path: Path, height: int = 8, width: int = 8, kind: str = "mean") -> None:
    """입력 [1,3,H,W]을 받아 점수를 내는 가짜 모델.
    mean: 입력 전체의 평균 (숫자 1개) / map: 입력 그대로(이상 지도처럼 여러 값) / nan: 항상 NaN / two: 출력 2개 (0번은 0, 1번은 평균)"""
    x = helper.make_tensor_value_info("input", TensorProto.FLOAT, [1, 3, height, width])
    if kind == "mean":
        node = helper.make_node("ReduceMean", ["input"], ["score"], keepdims=0)
        _save([node], [x], [helper.make_tensor_value_info("score", TensorProto.FLOAT, [])], path)
    elif kind == "map":
        node = helper.make_node("Identity", ["input"], ["map"])
        _save([node], [x], [helper.make_tensor_value_info("map", TensorProto.FLOAT, [1, 3, height, width])], path)
    elif kind == "nan":
        ten = helper.make_tensor("ten", TensorProto.FLOAT, [], [10.0])
        nodes = [helper.make_node("Sub", ["input", "ten"], ["neg"]), helper.make_node("Sqrt", ["neg"], ["nan_map"]),
                 helper.make_node("ReduceMean", ["nan_map"], ["score"], keepdims=0)]
        _save(nodes, [x], [helper.make_tensor_value_info("score", TensorProto.FLOAT, [])], path, [ten])
    elif kind == "two":
        zero = helper.make_tensor("zero", TensorProto.FLOAT, [], [0.0])
        nodes = [helper.make_node("Mul", ["input", "zero"], ["zeros"]), helper.make_node("ReduceMean", ["zeros"], ["a"], keepdims=0),
                 helper.make_node("ReduceMean", ["input"], ["b"], keepdims=0)]
        outputs = [helper.make_tensor_value_info(n, TensorProto.FLOAT, []) for n in ("a", "b")]
        _save(nodes, [x], outputs, path, [zero])
    else:
        raise ValueError(kind)


def write_face(model_dir: Path, face: int, threshold: float = 0.5, version: str = "t1", kind: str = "mean", size: int = 8, **meta) -> Path:
    """model_dir/face<N>/ 에 모델과 model.json 을 만든다. mean=0, std=1 로 두어 점수가 '픽셀 평균/255' 가 되게 한다."""
    folder = model_dir / f"face{face}"
    write_model(folder / "model.onnx", size, size, kind)
    content = {"version": version, "threshold": threshold, "input_size": [size, size], "mean": [0, 0, 0], "std": [1, 1, 1], **meta}
    (folder / "model.json").write_text(json.dumps(content), encoding="utf-8")
    return folder


def gray(value: int, size: int = 32) -> np.ndarray:
    """단색 BGR 이미지."""
    return np.full((size, size, 3), value, dtype=np.uint8)
