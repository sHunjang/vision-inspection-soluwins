"""이미지 파일 저장: 경로 규칙, 안전한 쓰기, 디스크 여유 확인.

저장 규칙
- 경로: <루트>/<날짜>/<제품ID>/<검사ID 앞 8자리>/f<면번호>.jpg  (DB에는 루트 아래 상대 경로만 기록)
  검사 ID 폴더가 있어서 같은 제품을 같은 날 다시 검사해도 이전 이미지를 덮어쓰지 않는다.
- 쓰기: 임시 파일에 먼저 쓰고 디스크에 반영한 뒤 이름을 바꾼다. 전원이 꺼져도 반쪽짜리 이미지가 남지 않는다.
- 경로 구분자는 항상 '/' 로 저장한다. (서버 PC, USB, 개발 PC에서 같은 경로로 통하도록)
설계 근거: docs/design/overview.md 6장
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import uuid
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

from vision_inspection.domain.models import NUM_FACES, FaceImage

logger = logging.getLogger(__name__)

_ILLEGAL_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f]')  # Windows 파일 이름에 쓸 수 없는 문자
_RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
MAX_NAME_LENGTH = 64  # 제품 ID 폴더 이름 최대 길이
ID_DIR_LENGTH = 8  # 검사 ID 폴더 이름 길이
TEMP_SUFFIX = ".tmp"


class ImageStoreError(Exception):
    """이미지를 저장하지 못했을 때 발생한다. 메시지는 로그와 화면에 그대로 쓸 수 있다."""


def sanitize_name(name: str) -> str:
    """제품 ID를 폴더 이름으로 쓸 수 있게 바꾼다.

    사용할 수 없는 문자는 '_' 로 바꾸고, 양끝의 점과 공백은 지운다. ('..' 로 상위 폴더에 나가는 것을 막는다)
    Windows 예약 이름(CON 등)이면 앞에 '_' 를 붙이고, 너무 길면 자른다.
    """
    cleaned = _ILLEGAL_CHARS.sub("_", name).strip(" .")
    if not cleaned:
        return "_"
    cleaned = cleaned[:MAX_NAME_LENGTH].rstrip(" .") or "_"
    if cleaned.split(".")[0].upper() in _RESERVED_NAMES:
        cleaned = f"_{cleaned}"
    return cleaned


def build_rel_path(started_at: datetime, product_id: str, inspection_id: uuid.UUID, face: int) -> str:
    """검사 정보로 이미지의 상대 경로(구분자 '/')를 만든다."""
    if not 1 <= face <= NUM_FACES:
        raise ValueError(f"면 번호는 1~{NUM_FACES}이어야 합니다: {face}")
    return "/".join(
        (
            started_at.strftime("%Y-%m-%d"),
            sanitize_name(product_id),
            inspection_id.hex[:ID_DIR_LENGTH],
            f"f{face}.jpg",
        )
    )


class ImageStore:
    """이미지를 루트 폴더 아래에 저장한다. 카메라나 DB는 모른다."""

    def __init__(self, root: Path, jpeg_quality: int = 95) -> None:
        """root 는 이미지 저장 루트. 없으면 만든다."""
        if not 1 <= jpeg_quality <= 100:
            raise ValueError(f"JPEG 품질은 1~100이어야 합니다: {jpeg_quality}")
        self._root = root
        self._quality = jpeg_quality
        try:
            self._root.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            logger.error("이미지 저장 폴더를 만들 수 없습니다: %s (%s)", root, exc)
            raise ImageStoreError(f"이미지 저장 폴더를 만들 수 없습니다: {root}") from exc

    @property
    def root(self) -> Path:
        """이미지 저장 루트."""
        return self._root

    def free_gb(self) -> float:
        """저장 루트가 있는 디스크의 남은 용량(GB)."""
        return shutil.disk_usage(self._root).free / 1024**3

    def absolute_path(self, rel_path: str) -> Path:
        """상대 경로를 실제 파일 경로로 바꾼다. 루트 밖을 가리키면 거부한다."""
        full = (self._root / rel_path).resolve()
        if not full.is_relative_to(self._root.resolve()):
            raise ImageStoreError(f"저장 루트 밖을 가리키는 경로입니다: {rel_path}")
        return full

    def save(
        self,
        image: np.ndarray,
        *,
        inspection_id: uuid.UUID,
        product_id: str,
        started_at: datetime,
        face: int,
        captured_at: datetime,
    ) -> FaceImage:
        """이미지 1장을 JPEG로 저장하고, DB에 기록할 FaceImage 를 돌려준다.

        실패하면 ImageStoreError. 실패해도 반쪽짜리 파일은 남지 않는다.
        """
        self._check_image(image)
        rel_path = build_rel_path(started_at, product_id, inspection_id, face)
        target = self.absolute_path(rel_path)

        ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, self._quality])
        if not ok:
            logger.error("JPEG 인코딩 실패: 면 %d, 검사 %s", face, inspection_id)
            raise ImageStoreError(f"이미지를 JPEG로 변환하지 못했습니다 (면 {face})")

        self._write_atomically(target, encoded.tobytes(), face)
        logger.info("이미지 저장: %s", rel_path)
        return FaceImage(face=face, rel_path=rel_path, captured_at=captured_at)

    @staticmethod
    def _check_image(image: object) -> None:
        """저장할 수 있는 이미지 배열인지 확인한다."""
        if not isinstance(image, np.ndarray) or image.size == 0:
            raise ImageStoreError("저장할 이미지가 비어 있습니다")
        if image.dtype != np.uint8 or image.ndim not in (2, 3):
            raise ImageStoreError(f"지원하지 않는 이미지 형식입니다 (dtype={image.dtype}, ndim={image.ndim})")

    @staticmethod
    def _write_atomically(target: Path, data: bytes, face: int) -> None:
        """임시 파일에 쓰고 디스크에 반영한 뒤 이름을 바꾼다. 실패하면 임시 파일을 지운다."""
        temp = target.with_name(target.name + TEMP_SUFFIX)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            with open(temp, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp, target)
        except OSError as exc:
            logger.error("이미지 저장 실패: %s (%s)", target, exc)
            temp.unlink(missing_ok=True)
            raise ImageStoreError(f"이미지를 저장하지 못했습니다 (면 {face}): {exc}") from exc
