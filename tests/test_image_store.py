"""storage/image_store.py 테스트: 경로 규칙, 안전한 쓰기, 잘못된 입력."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path

import cv2
import numpy as np
import pytest

from vision_inspection.domain.models import validate_rel_path
from vision_inspection.storage.image_store import (
    ImageStore,
    ImageStoreError,
    build_rel_path,
    sanitize_name,
)

NOW = datetime(2026, 12, 4, 9, 30, 15, tzinfo=UTC)
_DEFAULT = object()  # "이미지를 지정하지 않음" 표시 (None 도 잘못된 입력으로 시험해야 하므로 None 과 구분)


def _image(h: int = 48, w: int = 64) -> np.ndarray:
    """무늬가 있는 테스트 이미지 (JPEG 압축 후에도 크기를 비교할 수 있다)."""
    img = np.zeros((h, w, 3), dtype=np.uint8)
    img[:, : w // 2] = (30, 120, 220)
    return img


def _save(store: ImageStore, *, product_id="P0001", face=1, inspection_id=None, image=_DEFAULT):
    """검사 정보를 채워 저장하는 도우미."""
    return store.save(
        _image() if image is _DEFAULT else image,
        inspection_id=inspection_id or uuid.uuid4(),
        product_id=product_id,
        started_at=NOW,
        face=face,
        captured_at=NOW,
    )


# ---------- 이름 정리 ----------

@pytest.mark.parametrize(
    "raw,expected",
    [
        ("P0001", "P0001"),
        ("제품-가나다", "제품-가나다"),
        ("a/b\\c", "a_b_c"),
        ('x:y*z?"<>|', "x_y_z_____"),
        ("..", "_"),
        ("../../etc", "_.._etc"),
        ("  ", "_"),
        ("", "_"),
        ("name. ", "name"),
        ("CON", "_CON"),
        ("nul.txt", "_nul.txt"),
    ],
)
def test_sanitize_name(raw, expected):
    """폴더 이름으로 쓸 수 없는 문자와 상위 폴더 탈출, 예약 이름이 안전하게 바뀐다."""
    assert sanitize_name(raw) == expected


def test_sanitize_name_truncates():
    """너무 긴 이름은 잘린다."""
    assert len(sanitize_name("A" * 500)) <= 64


# ---------- 경로 규칙 ----------

def test_build_rel_path_format():
    """경로는 날짜/제품ID/검사ID앞8자리/f면.jpg 이고 구분자는 '/' 이다."""
    iid = uuid.UUID("12345678-1234-5678-1234-567812345678")
    assert build_rel_path(NOW, "P0001", iid, 3) == "2026-12-04/P0001/12345678/f3.jpg"


@pytest.mark.parametrize("face", [0, 6])
def test_build_rel_path_rejects_bad_face(face):
    """면 번호가 1~5가 아니면 거부된다."""
    with pytest.raises(ValueError):
        build_rel_path(NOW, "P0001", uuid.uuid4(), face)


@pytest.mark.parametrize("product_id", ["P0001", "../../evil", "C:\\x", "한글 제품", "CON", ""])
def test_rel_path_always_valid_for_db(product_id):
    """어떤 제품 ID가 와도 만들어진 경로는 DB 규칙(상대 경로)을 통과한다."""
    validate_rel_path(build_rel_path(NOW, product_id, uuid.uuid4(), 1))


# ---------- 저장 ----------

def test_save_writes_readable_jpeg(tmp_path):
    """저장한 파일은 읽을 수 있고 크기가 같다. 반환값에 상대 경로가 들어 있다."""
    store = ImageStore(tmp_path)
    face = _save(store, face=2)
    path = tmp_path / face.rel_path
    assert path.is_file()
    decoded = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
    assert decoded.shape == (48, 64, 3)
    assert face.face == 2
    assert face.captured_at == NOW


def test_no_temp_file_left(tmp_path):
    """저장이 끝나면 임시 파일(.tmp)이 남지 않는다."""
    store = ImageStore(tmp_path)
    _save(store)
    assert list(tmp_path.rglob("*.tmp")) == []


def test_korean_product_id(tmp_path):
    """한글 제품 ID 폴더에도 저장되고 다시 읽힌다. (cv2.imwrite 는 한글 경로에서 실패하므로 직접 쓴다)"""
    store = ImageStore(tmp_path)
    face = _save(store, product_id="제품-가나다")
    assert (tmp_path / face.rel_path).is_file()


def test_same_product_reinspection_not_overwritten(tmp_path):
    """같은 제품을 같은 날 다시 검사해도 이전 이미지를 덮어쓰지 않는다."""
    store = ImageStore(tmp_path)
    a = _save(store, product_id="P0001")
    b = _save(store, product_id="P0001")
    assert a.rel_path != b.rel_path
    assert (tmp_path / a.rel_path).is_file() and (tmp_path / b.rel_path).is_file()


def test_five_faces_in_one_folder(tmp_path):
    """한 검사의 5면은 같은 폴더에 f1~f5 로 저장된다."""
    store = ImageStore(tmp_path)
    iid = uuid.uuid4()
    faces = [_save(store, inspection_id=iid, face=n) for n in range(1, 6)]
    assert len({f.rel_path.rsplit("/", 1)[0] for f in faces}) == 1
    assert [f.rel_path.rsplit("/", 1)[1] for f in faces] == ["f1.jpg", "f2.jpg", "f3.jpg", "f4.jpg", "f5.jpg"]


def test_grayscale_image_ok(tmp_path):
    """흑백(2차원) 이미지도 저장된다."""
    store = ImageStore(tmp_path)
    face = _save(store, image=np.full((20, 30), 128, dtype=np.uint8))
    assert (tmp_path / face.rel_path).is_file()


# ---------- 잘못된 입력과 실패 ----------

@pytest.mark.parametrize(
    "bad",
    [None, np.zeros((0, 0, 3), dtype=np.uint8), np.zeros((10, 10, 3), dtype=np.float32), np.zeros(10, dtype=np.uint8)],
)
def test_invalid_image_rejected(tmp_path, bad):
    """비어 있거나 형식이 맞지 않는 이미지는 ImageStoreError 로 거부되고 파일이 생기지 않는다."""
    store = ImageStore(tmp_path)
    with pytest.raises(ImageStoreError):
        _save(store, image=bad)
    assert list(tmp_path.rglob("*.jpg")) == []


def test_root_is_a_file(tmp_path):
    """저장 루트로 지정한 곳이 파일이면 ImageStoreError."""
    blocker = tmp_path / "file.txt"
    blocker.write_text("x")
    with pytest.raises(ImageStoreError):
        ImageStore(blocker / "images")


def test_failed_write_leaves_no_temp(tmp_path, monkeypatch):
    """이름 바꾸기에서 실패해도 임시 파일이 남지 않고 ImageStoreError 가 난다."""
    store = ImageStore(tmp_path)

    def boom(*_args, **_kwargs):
        raise OSError("디스크 오류 흉내")

    monkeypatch.setattr("vision_inspection.storage.image_store.os.replace", boom)
    with pytest.raises(ImageStoreError, match="저장하지 못했습니다"):
        _save(store)
    assert list(tmp_path.rglob("*.tmp")) == []
    assert list(tmp_path.rglob("*.jpg")) == []


def test_absolute_path_blocks_escape(tmp_path):
    """루트 밖을 가리키는 상대 경로는 거부된다."""
    store = ImageStore(tmp_path / "root")
    with pytest.raises(ImageStoreError):
        store.absolute_path("../outside.jpg")


def test_invalid_quality():
    """JPEG 품질 범위를 벗어나면 거부된다."""
    with pytest.raises(ValueError):
        ImageStore(Path("."), jpeg_quality=0)


def test_free_gb_positive(tmp_path):
    """디스크 여유 용량은 0보다 크다."""
    assert ImageStore(tmp_path).free_gb() > 0
