"""사진 품질 검사 시험."""
import cv2
import numpy as np

from vision_inspection.quality import QualityLimits, check_all, check_quality


def textured(seed=0):
    rng = np.random.default_rng(seed)
    return rng.integers(60, 200, (240, 320, 3), dtype=np.uint8)   # 밝기 중간, 디테일 많음


def test_good_image_passes():
    assert check_quality(textured()) is None


def test_dark_bright_blur_detected():
    img = textured()
    assert check_quality((img * 0.1).astype(np.uint8)) == "너무 어두움"
    assert check_quality(np.clip(img.astype(int) + 140, 0, 255).astype(np.uint8)) == "너무 밝음"
    assert check_quality(cv2.GaussianBlur(img, (0, 0), 25)) == "초점 흐림"


def test_limits_from_config_and_check_all():
    lim = QualityLimits.from_config({"blur": 1e9})        # 기준을 극단으로 올리면 정상 사진도 흐림
    assert check_quality(textured(), lim) == "초점 흐림"
    assert QualityLimits.from_config(None) == QualityLimits()
    out = check_all({"front": textured(), "top": np.zeros((50, 50, 3), np.uint8)})
    assert out == {"top": "너무 어두움"}
