"""camera/sample_media.py 테스트: 개발용 샘플 이미지 만들기."""

from __future__ import annotations

import cv2
import numpy as np
import pytest

from vision_inspection.camera.sample_media import make_sample_image, write_sample_media


def test_image_shape_and_type():
    """지정한 크기의 3채널 이미지가 나온다."""
    image = make_sample_image(face=1, index=0, size=(120, 200))
    assert image.shape == (120, 200, 3)
    assert image.dtype == np.uint8


def test_same_seed_same_image():
    """같은 입력이면 같은 그림이 나온다. (테스트가 흔들리지 않게)"""
    assert np.array_equal(make_sample_image(2, 3, seed=7), make_sample_image(2, 3, seed=7))


def test_faces_and_indexes_differ():
    """면이나 순번이 다르면 다른 그림이다."""
    base = make_sample_image(1, 0)
    assert not np.array_equal(base, make_sample_image(2, 0))
    assert not np.array_equal(base, make_sample_image(1, 1))


def test_write_creates_five_folders(tmp_path):
    """face1~face5 폴더에 요청한 수만큼 읽을 수 있는 JPEG 가 만들어진다."""
    written = write_sample_media(tmp_path, count=3, size=(60, 80))
    assert len(written) == 15
    for face in range(1, 6):
        assert len(list((tmp_path / f"face{face}").glob("*.jpg"))) == 3
    decoded = cv2.imdecode(np.fromfile(written[0], dtype=np.uint8), cv2.IMREAD_COLOR)
    assert decoded.shape == (60, 80, 3)


def test_write_works_in_korean_path(tmp_path):
    """한글이 들어간 폴더에도 만들어진다."""
    assert len(write_sample_media(tmp_path / "샘플 폴더", count=1, size=(30, 40))) == 5


def test_invalid_count(tmp_path):
    """count 가 1 미만이면 거부된다."""
    with pytest.raises(ValueError):
        write_sample_media(tmp_path, count=0)
