"""inference/ 테스트: 가짜 ONNX 모델로 전처리, 점수, 판정, 모델 폴더 검사를 확인한다."""

from __future__ import annotations

import json

import numpy as np
import pytest
from onnx_helpers import gray, write_face

from vision_inspection.domain.models import Result
from vision_inspection.inference.base import FaceVerdict, InferenceResult, ModelError
from vision_inspection.inference.loader import load_inferencer, read_spec


def test_판정은_기준값으로_나눈_점수와_이상_여부를_준다():
    ok = FaceVerdict(1, 0.2, 0.5)
    ng = FaceVerdict(2, 0.5, 0.5)  # 기준과 같으면 이상
    assert ok.result is Result.OK and ok.score == pytest.approx(0.4)
    assert ng.result is Result.NG and ng.score == pytest.approx(1.0)


def test_한_면이라도_이상이면_NG이고_점수는_가장_큰_값():
    result = InferenceResult("v", {1: FaceVerdict(1, 0.1, 0.5), 2: FaceVerdict(2, 0.9, 0.5)})
    assert result.result is Result.NG and result.score == pytest.approx(1.8)
    assert InferenceResult("v", {1: FaceVerdict(1, 0.1, 0.5)}).result is Result.OK


def test_모델을_읽고_점수를_낸다(tmp_path):
    write_face(tmp_path, 1, threshold=0.5)
    inferencer = load_inferencer(tmp_path)
    assert inferencer.faces == (1,) and inferencer.model_version == "t1"
    dark = inferencer.predict({1: gray(51)})  # 51/255 = 0.2
    assert dark.verdicts[1].raw_score == pytest.approx(0.2, abs=1e-4) and dark.result is Result.OK
    bright = inferencer.predict({1: gray(230)})  # 0.90
    assert bright.result is Result.NG


def test_전처리는_RGB_정규화_NCHW(tmp_path):
    write_face(tmp_path, 1, size=4, mean=[0.5, 0.0, 0.0], std=[0.5, 1, 1])
    model = load_inferencer(tmp_path)._models[1]
    bgr = np.zeros((10, 10, 3), np.uint8)
    bgr[:, :, 2] = 255  # BGR 의 R 채널만 켬 -> RGB 로 바뀌면 0번 채널이 1.0
    out = model.preprocess(bgr)
    assert out.shape == (1, 3, 4, 4) and out.dtype == np.float32 and out.flags.c_contiguous
    assert out[0, 0].min() == pytest.approx(1.0)  # (1.0 - 0.5) / 0.5
    assert out[0, 1].max() == 0 and out[0, 2].max() == 0


def test_출력이_이상_지도여도_최댓값을_점수로_쓴다(tmp_path):
    write_face(tmp_path, 1, kind="map", threshold=0.5)
    image = gray(0)
    image[4:8, 4:8] = (255, 255, 255)  # 일부분만 밝음 (32→8 축소 때 한 칸이 되는 4×4 블록)
    result = load_inferencer(tmp_path).predict({1: image})
    assert result.verdicts[1].raw_score == pytest.approx(1.0, abs=1e-3) and result.result is Result.NG
    # 전체 평균으로 점수를 내는 모델이었다면 이 정도 이상은 묻혔을 것이다: 지도의 최댓값을 쓰는 이유


def test_점수_출력_번호를_고를_수_있다(tmp_path):
    write_face(tmp_path, 1, kind="two", score_output=0, threshold=0.5)
    write_face(tmp_path, 2, kind="two", score_output=1, threshold=0.5)
    result = load_inferencer(tmp_path).predict({1: gray(230), 2: gray(230)})
    assert result.verdicts[1].raw_score == 0 and result.verdicts[2].raw_score > 0.5


def test_모델이_있는_면만_판정하고_없는_면은_건너뛴다(tmp_path):
    write_face(tmp_path, 2)
    write_face(tmp_path, 4, version="t2")
    inferencer = load_inferencer(tmp_path)
    assert inferencer.faces == (2, 4) and inferencer.model_version == "t1+t2"
    result = inferencer.predict({1: gray(10), 2: gray(10), 4: gray(10), 5: gray(10)})
    assert sorted(result.verdicts) == [2, 4]


def test_판정할_면이_하나도_없으면_예외(tmp_path):
    write_face(tmp_path, 1)
    with pytest.raises(ValueError, match="판정할 수 있는 면"):
        load_inferencer(tmp_path).predict({3: gray(10)})


def test_점수가_NaN이면_OK로_넘어가지_않고_예외(tmp_path):
    write_face(tmp_path, 1, kind="nan")
    with pytest.raises(ValueError, match="올바르지 않은 점수"):
        load_inferencer(tmp_path).predict({1: gray(10)})


def test_이미지_모양이_잘못되면_예외(tmp_path):
    write_face(tmp_path, 1)
    inferencer = load_inferencer(tmp_path)
    with pytest.raises(ValueError, match="3채널"):
        inferencer.predict({1: np.zeros((8, 8), np.uint8)})


def test_모델_폴더_검사(tmp_path):
    with pytest.raises(ModelError, match="찾을 수 없습니다"):
        load_inferencer(tmp_path / "없음")
    with pytest.raises(ModelError, match="face1~face5"):
        load_inferencer(tmp_path)


def _spec_error(tmp_path, mutate, match):
    """model.json 을 mutate 로 바꾼 뒤 읽을 때 오류가 나는지 확인한다."""
    folder = write_face(tmp_path, 1)
    meta = json.loads((folder / "model.json").read_text(encoding="utf-8"))
    mutate(meta)
    (folder / "model.json").write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(ModelError, match=match):
        read_spec(1, folder)


@pytest.mark.parametrize(
    "mutate,match",
    [
        (lambda m: m.pop("threshold"), "threshold"),
        (lambda m: m.update(threshold=0), "threshold"),
        (lambda m: m.update(threshold=-1.5), "threshold"),
        (lambda m: m.update(threshold="높음"), "threshold"),
        (lambda m: m.update(threshold=float("inf")), "threshold"),
        (lambda m: m.update(threshold=True), "threshold"),
        (lambda m: m.pop("version"), "version"),
        (lambda m: m.update(version="  "), "version"),
        (lambda m: m.pop("input_size"), "input_size"),
        (lambda m: m.update(input_size=[256]), "input_size"),
        (lambda m: m.update(input_size=[0, 256]), "input_size"),
        (lambda m: m.update(mean=[0.5]), "mean"),
        (lambda m: m.update(std=["a", "b", "c"]), "std"),
        (lambda m: m.update(score_output=-1), "score_output"),
        (lambda m: m.update(score_output=1.5), "score_output"),
    ],
)
def test_model_json이_잘못되면_이유를_알린다(tmp_path, mutate, match):
    _spec_error(tmp_path, mutate, match)


def test_파일이_없거나_깨졌을_때(tmp_path):
    folder = write_face(tmp_path, 1)
    (folder / "model.json").write_text("{깨진 json", encoding="utf-8")
    with pytest.raises(ModelError, match="읽지 못했습니다"):
        read_spec(1, folder)
    (folder / "model.json").write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(ModelError, match="형식"):
        read_spec(1, folder)
    (folder / "model.json").unlink()
    with pytest.raises(ModelError, match="model.json 가 없습니다"):
        read_spec(1, folder)
    (folder / "model.onnx").unlink()
    with pytest.raises(ModelError, match="model.onnx 가 없습니다"):
        read_spec(1, folder)


def test_깨진_ONNX_파일과_없는_출력_번호는_시작할_때_알린다(tmp_path):
    folder = write_face(tmp_path, 1)
    (folder / "model.onnx").write_bytes(b"this is not onnx")
    with pytest.raises(ModelError, match="모델을 읽지 못했습니다"):
        load_inferencer(tmp_path)
    write_face(tmp_path, 1, score_output=3)
    with pytest.raises(ModelError, match="3번 출력"):
        load_inferencer(tmp_path)


def test_한_면의_모델이_잘못되면_다른_면이_정상이어도_알린다(tmp_path):
    write_face(tmp_path, 1)
    folder = write_face(tmp_path, 2)
    (folder / "model.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ModelError, match="면 2"):
        load_inferencer(tmp_path)
