"""검사 영역 자르기와 위치 보정 시험."""
import cv2
import numpy as np
import pytest

from vision_inspection.preprocess import Preprocess, Roi, align_translation, save_settings


def scene(seed=3):
    """디테일이 있는 시험용 사진(무늬 + 도형)."""
    rng = np.random.default_rng(seed)
    img = cv2.GaussianBlur(rng.integers(0, 255, (300, 400, 3), dtype=np.uint8), (0, 0), 2)
    cv2.rectangle(img, (120, 80), (260, 200), (255, 255, 255), -1)
    cv2.circle(img, (320, 220), 30, (0, 0, 255), -1)
    return img


def test_roi_crop_and_validation():
    img = np.zeros((100, 200, 3), np.uint8)
    roi = Roi.from_list([0.25, 0.5, 0.75, 1.0])
    assert roi.crop(img).shape == (50, 100, 3)
    assert roi.box(200, 100) == (50, 50, 150, 100)
    for bad in ([0.5, 0, 0.5, 1], [0, 0, 1.2, 1], [0.6, 0, 0.4, 1]):
        with pytest.raises(ValueError):
            Roi.from_list(bad)


@pytest.mark.parametrize("dx,dy", [(6, -4), (-10, 8), (0, 0)])
def test_alignment_recovers_known_shift(dx, dy):
    ref = scene()
    moved = cv2.warpAffine(ref, np.float32([[1, 0, dx], [0, 1, dy]]), (400, 300),
                           borderMode=cv2.BORDER_REPLICATE)
    aligned, _ = align_translation(moved, ref)
    inner = (slice(40, 260), slice(40, 360))            # 가장자리(채워진 부분)는 빼고 비교
    before = np.abs(moved[inner].astype(int) - ref[inner]).mean()
    after = np.abs(aligned[inner].astype(int) - ref[inner]).mean()
    assert after < 2.0 and (after < before or before < 2.0)


def test_alignment_refuses_huge_or_unreliable_shift():
    ref = scene()
    far = cv2.warpAffine(ref, np.float32([[1, 0, 120], [0, 1, 0]]), (400, 300))   # 30% 이동
    out, shift = align_translation(far, ref)
    assert shift == (0.0, 0.0) and np.array_equal(out, far)
    noise = np.random.default_rng(1).integers(0, 255, ref.shape, dtype=np.uint8)
    assert align_translation(noise, ref)[1] == (0.0, 0.0)


def test_settings_roundtrip_and_apply(tmp_path):
    ref = scene()
    save_settings(tmp_path, Roi.from_list([0.2, 0.2, 0.8, 0.8]), ref)
    pre = Preprocess.load(tmp_path)
    prepared, cropped = pre.apply(ref)
    assert prepared.shape == ref.shape and cropped.shape == (180, 240, 3)
    save_settings(tmp_path, None, None)
    assert Preprocess.load(tmp_path) is None and not (tmp_path / "roi.json").exists()


def test_broken_roi_json_is_ignored(tmp_path):
    (tmp_path / "roi.json").write_text("{깨진", encoding="utf-8")
    assert Preprocess.load(tmp_path) is None
    (tmp_path / "roi.json").write_text('{"roi": null, "align": true}', encoding="utf-8")  # 기준 사진 없음
    assert Preprocess.load(tmp_path) is None


def test_judge_uses_roi_from_model_folder(tmp_path):
    """모델 폴더의 roi.json 대로 영역만 잘라서 판정한다. (시험용 모델은 밝기 평균이 점수)"""
    from tests.test_judge import make_model
    from vision_inspection.judge import FaceJudge

    img = np.zeros((100, 200, 3), np.uint8)
    img[:, 100:] = 255                                  # 왼쪽 절반 어두움, 오른쪽 절반 밝음
    make_model(tmp_path / "left", threshold=0.5)
    make_model(tmp_path / "right", threshold=0.5)
    save_settings(tmp_path / "left", Roi.from_list([0, 0, 0.5, 1]), None)
    save_settings(tmp_path / "right", Roi.from_list([0.5, 0, 1, 1]), None)
    left, right = FaceJudge(tmp_path / "left").judge(img), FaceJudge(tmp_path / "right").judge(img)
    assert left.result == "OK" and right.result == "NG"
    assert right.roi == Roi.from_list([0.5, 0, 1, 1]) and right.prepared is None   # 위치 보정 안 씀


def test_overlay_with_roi_only_changes_inside_and_draws_outline():
    from vision_inspection.heatmap import make_overlay

    frame = np.full((100, 200, 3), 100, np.uint8)
    amap = np.full((256, 256), 300.0, np.float32)
    roi = Roi.from_list([0.5, 0.25, 1.0, 0.75])
    out = make_overlay(frame, amap, 100.0, roi)
    assert np.array_equal(out[:, :90], frame[:, :90])             # 영역 왼쪽 바깥은 그대로
    assert np.abs(out[40:60, 120:180].astype(int) - 100).max() > 40   # 영역 안은 색이 입혀짐
    assert tuple(out[25, 120]) == (200, 200, 200)                  # 영역 테두리 선
