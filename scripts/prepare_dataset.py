"""촬영 사진을 학습용 폴더로 정리하고 장수를 보여 준다.  실행: python scripts/prepare_dataset.py"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from vision_inspection.config import load_config
from vision_inspection.dataset import build_dataset


def main() -> None:
    """설정의 데이터 폴더에서 capture 를 읽어 dataset 폴더에 정리한다."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    data = (ROOT / load_config(ROOT / "configs" / "config.local.yaml")["paths"]["data"]).resolve()
    count = build_dataset(data / "capture", data / "dataset")
    for key, n in sorted(count.items()):
        print(f"{key}: 새로 {n}장")
    print(f"합계 새로 {sum(count.values())}장 -> {data / 'dataset'}")


if __name__ == "__main__":
    main()
