"""DB에 못 올린 기록(result.json)을 다시 올린다. 이미 올린 것은 건너뛴다.

실행: python scripts/upload_pending.py
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from vision_inspection.config import load_config
from vision_inspection.db import RecordDb
from vision_inspection.records import read_record


def main() -> None:
    """촬영 폴더들을 훑어 result.json 이 있는 폴더를 DB에 올린다."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = load_config(ROOT / "configs" / "config.local.yaml")
    db = RecordDb(cfg["database"])
    data_dir = (ROOT / cfg["paths"]["data"]).resolve() / "capture"
    ok = fail = 0
    for rec in sorted(data_dir.glob("*/result.json")):
        if db.save(rec.parent, read_record(rec.parent)):
            ok += 1
        else:
            fail += 1
    print(f"성공 {ok}건, 실패 {fail}건")


if __name__ == "__main__":
    main()
