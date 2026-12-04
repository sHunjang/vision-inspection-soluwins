"""USB 내보내기(B)가 만든 manifest.csv 를 읽는다. (쓰는 쪽: storage/usb_export.py)"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

from vision_inspection.domain.models import NUM_FACES, validate_rel_path
from vision_inspection.storage.usb_export import MANIFEST_HEADER, MANIFEST_NAME


class DatasetError(Exception):
    """데이터 준비를 시작할 수 없거나 입력이 잘못되었을 때. 메시지는 그대로 보여줄 수 있는 한국어 문장이다."""


@dataclass(frozen=True)
class ManifestEntry:
    """이미지 1장과 그 검사의 라벨."""

    inspection_id: str
    product_id: str
    face: int
    rel_path: str
    human_result: str  # "OK", "NG", 확정 전이면 ""
    defect_type: str
    image_path: Path  # 내보내기 폴더 안의 실제 이미지 경로


def read_manifest(export_dir: Path) -> list[ManifestEntry]:
    """내보내기 폴더(manifest.csv 와 images/ 가 있는 곳)를 읽는다. 폴더나 열이 잘못되었으면 DatasetError."""
    path = export_dir / MANIFEST_NAME
    if not path.is_file():
        raise DatasetError(f"{MANIFEST_NAME} 를 찾을 수 없습니다: {export_dir} (USB 내보내기로 만든 폴더를 지정하세요)")
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        missing = [col for col in MANIFEST_HEADER if col not in (reader.fieldnames or [])]
        if missing:
            raise DatasetError(f"{MANIFEST_NAME} 에 필요한 열이 없습니다: {', '.join(missing)}")
        entries = []
        for line_no, row in enumerate(reader, start=2):
            entries.append(_parse_row(row, line_no, export_dir))
    return entries


def _parse_row(row: dict[str, str], line_no: int, export_dir: Path) -> ManifestEntry:
    """CSV 한 줄을 검사하고 ManifestEntry 로 바꾼다."""
    try:
        face = int(row["face"])
        rel = validate_rel_path(row["rel_path"])
    except ValueError as exc:
        raise DatasetError(f"{MANIFEST_NAME} {line_no}번째 줄이 잘못되었습니다: {exc}") from exc
    if not 1 <= face <= NUM_FACES:
        raise DatasetError(f"{MANIFEST_NAME} {line_no}번째 줄의 면 번호가 범위를 벗어났습니다: {face}")
    if row["human_result"] not in ("", "OK", "NG"):
        raise DatasetError(f"{MANIFEST_NAME} {line_no}번째 줄의 판정이 올바르지 않습니다: {row['human_result']!r}")
    return ManifestEntry(
        inspection_id=row["inspection_id"], product_id=row["product_id"], face=face, rel_path=rel,
        human_result=row["human_result"], defect_type=row["defect_type"], image_path=export_dir / "images" / rel,
    )
