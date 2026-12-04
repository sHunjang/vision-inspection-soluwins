r"""USB 로 내보낸 폴더를 AI 학습용 폴더로 정리한다. (4단계 데이터 정제)

사용법 (PowerShell, 개발 PC):
    python scripts\prepare_dataset.py --export F:\vision-export\2026-12-01_2026-12-14 --out ..\vision-data\dataset-v1
    python scripts\prepare_dataset.py --export ... --out ... --test-ratio 0.3 --keep-flagged

결과 폴더에 면별 normal / normal_test / abnormal 폴더와 dataset_report.csv(모든 이미지의 포함/제외 이유)가 만들어진다.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from vision_inspection.dataset.build import BuildOptions, build_dataset
from vision_inspection.dataset.manifest import DatasetError
from vision_inspection.dataset.quality import QualityLimits


def main() -> int:
    """데이터를 정리하고 면별 결과를 출력한다. 성공 0, 입력 오류 2."""
    parser = argparse.ArgumentParser(description="학습 데이터 준비")
    parser.add_argument("--export", type=Path, required=True, help="USB 내보내기 폴더 (manifest.csv 가 있는 곳)")
    parser.add_argument("--out", type=Path, required=True, help="결과를 만들 폴더 (비어 있거나 없어야 함)")
    parser.add_argument("--test-ratio", type=float, default=0.2, help="정상 이미지 중 시험용 비율 (기본 0.2)")
    parser.add_argument("--keep-flagged", action="store_true", help="품질 문제가 있는 이미지도 포함한다")
    parser.add_argument("--min-brightness", type=float, default=QualityLimits.min_brightness)
    parser.add_argument("--max-brightness", type=float, default=QualityLimits.max_brightness)
    parser.add_argument("--min-sharpness", type=float, default=QualityLimits.min_sharpness)
    args = parser.parse_args()

    options = BuildOptions(
        test_ratio=args.test_ratio,
        limits=QualityLimits(args.min_brightness, args.max_brightness, args.min_sharpness),
        keep_flagged=args.keep_flagged,
    )
    try:
        report = build_dataset(args.export, args.out, options)
    except DatasetError as exc:
        print(f"오류: {exc}")
        return 2

    print(f"{'면':>3} {'학습(정상)':>10} {'시험(정상)':>10} {'불량':>6} {'제외':>6}")
    for face, c in report.faces.items():
        print(f"{face:>3} {c.train_normal:>10} {c.test_normal:>10} {c.abnormal:>6} {c.excluded:>6}")
    for warning in report.warnings:
        print(f"[경고] {warning}")
    print(f"처리 결과 표: {args.out / 'dataset_report.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
