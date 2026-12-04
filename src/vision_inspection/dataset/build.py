"""내보내기 폴더를 AI 학습용 폴더로 나눈다.

결과 구조 (면마다 별도 모델을 학습하는 이상 탐지 방식에 맞춘 Anomalib 의 Folder 형식):
    <out>/face1/normal/            학습용 정상(OK) 이미지
    <out>/face1/normal_test/       시험용 정상(OK) 이미지 (학습에 쓰지 않음)
    <out>/face1/abnormal/<불량유형>/  불량(NG) 이미지 (시험용. 이상 탐지는 정상만으로 학습하고 불량은 평가에만 쓴다)
    <out>/dataset_report.csv       모든 이미지의 처리 결과(포함 또는 제외 이유). 나중에 '왜 빠졌는지' 확인용
    <out>/face2/ ... face5/

규칙
- 사람이 확정한 검사만 쓴다. (미확정은 라벨이 없으므로 제외)
- 품질 문제가 있는 이미지는 제외한다. (keep_flagged 로 끌 수 있다)
- 학습/시험 나누기는 검사 ID 로 정해서 항상 같은 결과가 나온다. 한 검사의 이미지는 항상 같은 쪽에 들어간다.
- 출력 폴더는 비어 있거나 없어야 한다. (이전 결과와 섞이지 않게)
"""

from __future__ import annotations

import csv
import hashlib
import logging
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from vision_inspection.dataset.manifest import (
    DatasetError,
    ManifestEntry,
    read_manifest,
)
from vision_inspection.dataset.quality import (
    QualityLimits,
    add_group_problems,
    assess_image,
)
from vision_inspection.domain.models import NUM_FACES
from vision_inspection.storage.image_store import sanitize_name

logger = logging.getLogger(__name__)

REPORT_NAME = "dataset_report.csv"
MIN_TRAIN_RECOMMENDED = 50  # 면마다 학습용 정상 이미지가 이보다 적으면 경고 (이상 탐지의 일반적인 최소 규모의 보수적 기준)
SPLIT_BUCKETS = 100


@dataclass(frozen=True)
class BuildOptions:
    """데이터 준비 옵션."""

    test_ratio: float = 0.2  # 정상 이미지 중 시험용으로 떼어 둘 비율 (0 이상 1 미만)
    limits: QualityLimits = field(default_factory=QualityLimits)
    keep_flagged: bool = False  # True 이면 품질 문제가 있어도 포함한다


@dataclass
class FaceCounts:
    """면 1개의 결과 개수."""

    train_normal: int = 0
    test_normal: int = 0
    abnormal: int = 0
    excluded: int = 0


@dataclass
class BuildReport:
    """데이터 준비 결과 요약."""

    faces: dict[int, FaceCounts] = field(default_factory=lambda: {n: FaceCounts() for n in range(1, NUM_FACES + 1)})
    unconfirmed: int = 0  # 사람이 확정하지 않아 제외된 수
    warnings: list[str] = field(default_factory=list)


def split_of(inspection_id: str, test_ratio: float) -> str:
    """검사 ID 로 'train' 또는 'test' 를 정한다. 같은 ID 는 언제나 같은 쪽이다."""
    bucket = int(hashlib.sha1(inspection_id.encode("utf-8")).hexdigest(), 16) % SPLIT_BUCKETS
    return "test" if bucket < test_ratio * SPLIT_BUCKETS else "train"


def _target(out_dir: Path, entry: ManifestEntry, split: str) -> Path:
    """이미지를 복사할 경로. 파일 이름은 '제품ID_검사ID앞8자리.확장자' 라서 어느 검사인지 알 수 있다."""
    face_dir = out_dir / f"face{entry.face}"
    name = f"{sanitize_name(entry.product_id)}_{entry.inspection_id[:8]}{entry.image_path.suffix.lower() or '.jpg'}"
    if entry.human_result == "NG":
        return face_dir / "abnormal" / sanitize_name(entry.defect_type or "unknown") / name
    return face_dir / ("normal_test" if split == "test" else "normal") / name


def _check_out_dir(out_dir: Path) -> None:
    """출력 폴더가 비어 있거나 없는지 확인한다."""
    if out_dir.exists() and (not out_dir.is_dir() or any(out_dir.iterdir())):
        raise DatasetError(f"출력 폴더가 비어 있지 않습니다: {out_dir} (이전 결과와 섞이지 않도록 새 폴더를 지정하세요)")


def build_dataset(export_dir: Path, out_dir: Path, options: BuildOptions = BuildOptions()) -> BuildReport:
    """내보내기 폴더를 읽어 품질 검사 후 학습용 폴더로 나눈다. 입력이나 출력 폴더가 잘못되었으면 DatasetError."""
    if not 0 <= options.test_ratio < 1:
        raise DatasetError(f"시험 비율은 0 이상 1 미만이어야 합니다: {options.test_ratio}")
    _check_out_dir(out_dir)
    entries = read_manifest(export_dir)
    if not entries:
        raise DatasetError("manifest.csv 에 이미지가 없습니다")

    report = BuildReport()
    confirmed = [e for e in entries if e.human_result in ("OK", "NG")]
    report.unconfirmed = len(entries) - len(confirmed)
    qualities = add_group_problems([(e.face, assess_image(e.image_path, options.limits)) for e in confirmed])

    rows: list[tuple[str, ...]] = []
    for entry, quality in zip(confirmed, qualities, strict=True):
        counts = report.faces[entry.face]
        excluded = bool(quality.problems) and not options.keep_flagged
        split = split_of(entry.inspection_id, options.test_ratio)
        status = "제외" if excluded else "포함"
        destination = ""
        if excluded:
            counts.excluded += 1
        else:
            target = _target(out_dir, entry, split)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(entry.image_path, target)
            destination = str(target.relative_to(out_dir)).replace("\\", "/")
            if entry.human_result == "NG":
                counts.abnormal += 1
            elif split == "test":
                counts.test_normal += 1
            else:
                counts.train_normal += 1
        rows.append((
            status, entry.inspection_id, entry.product_id, str(entry.face), entry.human_result, entry.defect_type,
            f"{quality.brightness:.1f}", f"{quality.sharpness:.1f}", ", ".join(quality.problems), destination,
        ))

    _write_report(out_dir / REPORT_NAME, rows)
    _add_warnings(report)
    logger.info("학습 데이터 준비 완료: %s", {f: vars(c) for f, c in report.faces.items()})
    return report


def _write_report(path: Path, rows: list[tuple[str, ...]]) -> None:
    """처리 결과 표(CSV, 엑셀용 BOM)를 쓴다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    header = ("상태", "inspection_id", "product_id", "face", "human_result", "defect_type", "밝기", "선명도", "문제", "저장 위치")
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)


def _add_warnings(report: BuildReport) -> None:
    """학습에 문제가 될 수 있는 상황을 경고로 남긴다."""
    if report.unconfirmed:
        report.warnings.append(f"사람이 확정하지 않은 이미지 {report.unconfirmed}장은 제외했습니다")
    for face, counts in report.faces.items():
        total = counts.train_normal + counts.test_normal + counts.abnormal + counts.excluded
        if total == 0:
            report.warnings.append(f"면 {face}: 이미지가 없습니다")
            continue
        if counts.train_normal < MIN_TRAIN_RECOMMENDED:
            report.warnings.append(f"면 {face}: 학습용 정상 이미지가 {counts.train_normal}장입니다 (권장 {MIN_TRAIN_RECOMMENDED}장 이상)")
        if counts.abnormal == 0:
            report.warnings.append(f"면 {face}: 불량 이미지가 없어 성능을 평가할 수 없습니다")
        if counts.excluded and counts.excluded * 5 > total:
            report.warnings.append(f"면 {face}: 품질 문제로 제외된 이미지가 {counts.excluded}장({counts.excluded * 100 // total}%)입니다. 조명, 초점, 카메라 고정을 확인하세요")
