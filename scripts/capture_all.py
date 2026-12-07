"""5면을 한꺼번에 찍어 저장한다. (Enter: 촬영, q + Enter: 종료)

실행: python scripts/capture_all.py
"""
from __future__ import annotations

import logging
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from vision_inspection.config import load_config
from vision_inspection.multi_camera import CameraSet, save_set


def main() -> None:
    """설정의 cameras 항목으로 카메라 묶음을 열고, Enter마다 촬영한다."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = load_config(ROOT / "configs" / "config.local.yaml")
    data_dir = (ROOT / cfg["paths"]["data"]).resolve() / "capture"
    cams = CameraSet(cfg["cameras"])
    try:
        while input("Enter=촬영, q=종료 > ").strip().lower() != "q":
            t0 = time.perf_counter()
            frames, errors = cams.capture()
            save_set(frames, data_dir, time.strftime("%Y%m%d_%H%M%S"))
            print(f"성공 {sorted(frames)} / 실패 {errors} / {time.perf_counter() - t0:.2f}초")
    finally:
        cams.close()


if __name__ == "__main__":
    main()
