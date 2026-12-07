"""scripts/train_anomaly.py 의 보조 함수 테스트. (실제 학습은 무겁고 인터넷이 필요해서 하지 않는다)"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

from vision_inspection.inference.loader import read_spec

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "train_anomaly.py"


def _load():
    spec = importlib.util.spec_from_file_location("train_anomaly", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _touch(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x")


def test_한글_불량_폴더도_영문_임시_폴더로_복사한다(tmp_path):
    face = tmp_path / "face1"
    for i in range(3):
        _touch(face / "normal" / f"n{i}.jpg")
    _touch(face / "normal_test" / "t.png")
    _touch(face / "abnormal" / "납땜불량" / "a.jpg")
    _touch(face / "abnormal" / "스티커누락" / "b.jpg")
    _touch(face / "abnormal" / "메모.txt")  # 이미지가 아니면 무시

    staging = tmp_path / "stage"
    counts = _load().stage_face(face, staging)

    assert counts == {"normal": 3, "normal_test": 1, "abnormal": 2}
    names = [p.name for p in (staging / "abnormal").iterdir()]
    assert sorted(names) == ["00000.jpg", "00001.jpg"] and all(n.isascii() for n in names)


def test_폴더가_없으면_0장으로_센다(tmp_path):
    counts = _load().stage_face(tmp_path / "없음", tmp_path / "stage")
    assert counts == {"normal": 0, "normal_test": 0, "abnormal": 0}


def test_model_json은_추론_모듈이_읽을_수_있다(tmp_path):
    path = _load().write_model_json(tmp_path, "v9")
    assert json.loads(path.read_text(encoding="utf-8"))["version"] == "v9"
    (tmp_path / "model.onnx").write_bytes(b"")  # read_spec 은 meta 만 본다
    spec = read_spec(1, tmp_path)
    assert (spec.version, spec.threshold, spec.input_height, spec.input_width) == ("v9", 0.5, 256, 256)
    assert spec.mean == (0.0, 0.0, 0.0) and spec.std == (1.0, 1.0, 1.0)


def test_가중치_파일을_model_onnx_하나로_합친다(tmp_path):
    import numpy as np
    import onnx
    from onnx import TensorProto, helper, numpy_helper

    weight = numpy_helper.from_array(np.ones((64, 64), np.float32), "w")
    node = helper.make_node("MatMul", ["x", "w"], ["y"])
    graph = helper.make_graph(
        [node], "g",
        [helper.make_tensor_value_info("x", TensorProto.FLOAT, [1, 64])],
        [helper.make_tensor_value_info("y", TensorProto.FLOAT, [1, 64])],
        initializer=[weight],
    )
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)])
    path = tmp_path / "model.onnx"
    onnx.save(model, str(path), save_as_external_data=True, all_tensors_to_one_file=True, location="model.onnx.data", size_threshold=0)
    assert (tmp_path / "model.onnx.data").exists()

    _load().inline_weights(path)

    assert not (tmp_path / "model.onnx.data").exists()
    assert onnx.load(str(path), load_external_data=False).graph.initializer[0].data_location == 0  # DEFAULT(내장)
