"""실행 진입점: python -m vision_inspection [--config 설정파일경로]"""

from __future__ import annotations

import argparse
from pathlib import Path

from vision_inspection.app import DEFAULT_CONFIG_PATH, run


def main() -> int:
    """명령줄 인자를 읽어 프로그램을 실행한다."""
    parser = argparse.ArgumentParser(description="PCB 외관 검사 프로그램")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH, help="설정 파일 경로 (기본: configs/config.local.yaml)")
    args = parser.parse_args()
    return run(args.config)


if __name__ == "__main__":
    raise SystemExit(main())
