"""학습 함수의 입력 검사만 시험한다. (실제 학습은 오래 걸려서 직접 실행해 확인)"""
import pytest

pytest.importorskip("anomalib")

from vision_inspection.train import train_one


def test_too_few_images_rejected(tmp_path):
    (tmp_path / "a.jpg").write_bytes(b"x")
    with pytest.raises(ValueError):
        train_one(tmp_path, tmp_path / "out")
