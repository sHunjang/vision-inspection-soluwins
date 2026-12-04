"""카메라 없이 개발할 수 있도록 샘플 이미지를 만든다.

사용법 (PowerShell, vision-dev 환경):
    python scripts\\make_sample_media.py D:\\vision-data\\samples
    python scripts\\make_sample_media.py D:\\vision-data\\samples --count 10

만든 폴더를 config.local.yaml 의 camera.sample_dir 에 적고 camera.mode 를 file 로 두면 된다.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from vision_inspection.camera.sample_media import write_sample_media

logger = logging.getLogger("make_sample_media")


def main() -> int:
    """명령줄 인자를 읽어 샘플 이미지를 만든다."""
    parser = argparse.ArgumentParser(description="개발용 샘플 이미지 만들기")
    parser.add_argument("out_dir", type=Path, help="샘플을 저장할 폴더 (저장소 밖을 권장)")
    parser.add_argument("--count", type=int, default=5, help="면마다 만들 이미지 수 (기본 5)")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    written = write_sample_media(args.out_dir, count=args.count)
    logger.info("샘플 이미지 %d장을 만들었습니다: %s", len(written), args.out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
