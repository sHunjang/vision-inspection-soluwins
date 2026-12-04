"""실행 진입점: python -m vision_inspection [--config 설정파일경로]"""

from __future__ import annotations

import argparse
from pathlib import Path

from vision_inspection.app import DEFAULT_CONFIG_PATH, run


def main() -> int:
    """명령줄 인자를 읽어 프로그램을 실행한다."""
    parser = argparse.ArgumentParser(description="PCB 외관 검사 프로그램")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH, help="설정 파일 경로 (기본: configs/config.local.yaml)")
    parser.add_argument("--selftest", action="store_true", help="라이브러리를 점검하고 3초 뒤 스스로 종료한다 (빌드 확인용)")
    args = parser.parse_args()
    return run(args.config, selftest_ms=3000 if args.selftest else None)


if __name__ == "__main__":
    raise SystemExit(main())
