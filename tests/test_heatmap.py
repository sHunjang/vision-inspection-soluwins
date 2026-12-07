"""히트맵 겹치기 시험."""
import numpy as np

from vision_inspection.heatmap import MAX_WIDTH, make_overlay


def test_hot_spot_changes_pixels_only_there():
    frame = np.full((200, 400, 3), 128, np.uint8)
    amap = np.zeros((256, 256), np.float32)
    amap[20:60, 20:60] = 200.0  # 왼쪽 위만 이상 (임계값 100 보다 훨씬 큼)
    out = make_overlay(frame, amap, threshold=100.0)
    assert out.shape == frame.shape
    assert np.abs(out[10:40, 10:70].astype(int) - 128).max() > 40   # 이상 부분은 색이 바뀜
    assert np.array_equal(out[150:, 250:], frame[150:, 250:])       # 먼 정상 부분은 그대로


def test_normal_image_unchanged():
    frame = np.full((100, 100, 3), 90, np.uint8)
    out = make_overlay(frame, np.full((256, 256), 10.0, np.float32), threshold=100.0)
    assert np.array_equal(out, frame)


def test_large_frame_is_downscaled():
    out = make_overlay(np.zeros((2000, 4000, 3), np.uint8), np.zeros((256, 256), np.float32), 1.0)
    assert out.shape[1] == MAX_WIDTH
