"""검사 화면을 실행한다.  실행: python scripts/run_app.py"""
from __future__ import annotations

import sys
from pathlib import Path

# exe 로 묶었을 때는 exe 가 있는 폴더가, 평소에는 저장소 폴더가 기준이다.
ROOT = (
    Path(sys.executable).parent if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parents[1]
)
sys.path.insert(0, str(ROOT / "src"))

from PySide6.QtWidgets import QApplication

from vision_inspection.config import load_config
from vision_inspection.db import RecordDb
from vision_inspection.judge import ProductJudge
from vision_inspection.logs import setup_logging
from vision_inspection.multi_camera import CameraSet
from vision_inspection.quality import QualityLimits
from vision_inspection.window import MainWindow


def main() -> None:
    """설정을 읽어 카메라를 열고 검사 화면을 띄운다."""
    # 설정 파일을 바꿔서 실행할 수 있다. 예: python scripts/run_app.py configs/config.sample.local.yaml
    config_path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "configs" / "config.local.yaml"
    cfg = load_config(config_path)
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
        limits=QualityLimits.from_config(cfg.get("quality")),
        config_path=config_path,
    )
    win.show()
    code = app.exec()
    cams.close()
    sys.exit(code)


if __name__ == "__main__":
    main()
