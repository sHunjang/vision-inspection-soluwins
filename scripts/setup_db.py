"""기록 테이블을 만든다. (한 번만 실행)  실행: python scripts/setup_db.py"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from vision_inspection.config import load_config
from vision_inspection.db import RecordDb


def main() -> None:
    """설정의 database 항목으로 접속해 inspection_record 테이블을 만든다."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    RecordDb(load_config(ROOT / "configs" / "config.local.yaml")["database"]).create_table()
    print("inspection_record 테이블 준비 완료")


if __name__ == "__main__":
    main()
