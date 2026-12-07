"""카메라 1대로 한 장 찍어 화면에 보여 주고 저장한다.

실행: python scripts/capture_one.py   (q 키: 종료, s 키: 저장)
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from vision_inspection.camera import grab_latest, open_camera, save_frame
from vision_inspection.config import load_config


def main() -> None:
    """설정을 읽어 카메라를 열고, 화면에 보여 주면서 s 키로 저장한다."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = load_config(ROOT / "configs" / "config.local.yaml")
    data_dir = (ROOT / cfg["paths"]["data"]).resolve() / "capture"
    cap = open_camera(cfg["camera"]["source"])
    try:
        while True:
            frame = grab_latest(cap, flush=1)
            cv2.imshow("camera (s=save, q=quit)", frame)
            key = cv2.waitKey(1) & 0xFF
            if key == ord("s"):
                save_frame(frame, data_dir)
            elif key == ord("q"):
                break
    finally:
        cap.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
