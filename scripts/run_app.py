"""검사 화면을 실행한다.  실행: python scripts/run_app.py"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from PySide6.QtWidgets import QApplication

from vision_inspection.config import load_config
from vision_inspection.db import RecordDb
from vision_inspection.judge import ProductJudge
from vision_inspection.logs import setup_logging
from vision_inspection.multi_camera import CameraSet
from vision_inspection.window import MainWindow


def main() -> None:
    """설정을 읽어 카메라를 열고 검사 화면을 띄운다."""
    cfg = load_config(ROOT / "configs" / "config.local.yaml")
    logs = cfg["paths"].get("logs")
    setup_logging((ROOT / logs).resolve() if logs else None)
    app = QApplication(sys.argv)
    cams = CameraSet(cfg["cameras"])
    db = RecordDb(cfg["database"]) if "database" in cfg else None
    models = (ROOT / cfg["paths"].get("models", "../vision-models")).resolve()
    win = MainWindow(
        cams,
        (ROOT / cfg["paths"]["data"]).resolve() / "capture",
        cfg.get("products", []),
        cfg.get("defect_types", []),
        db,
        ProductJudge(models),
    )
    win.show()
    code = app.exec()
    cams.close()
    sys.exit(code)


if __name__ == "__main__":
    main()
