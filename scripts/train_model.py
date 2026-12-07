"""한 제품, 한 면의 모델을 학습한다.

실행 예: python scripts/train_model.py 제품A front
(dataset\\제품A\front\normal 의 사진으로 학습해 ..\vision-models\\제품A\front\\model.onnx 를 만든다)
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from vision_inspection.config import load_config
from vision_inspection.train import train_one


def main() -> None:
    """명령줄의 제품명, 면 이름으로 학습을 실행한다."""
    if len(sys.argv) != 3:
        sys.exit("사용법: python scripts/train_model.py <제품명> <면: front|back|left|right|top>")
    # 진행 표시줄의 특수문자가 한국어 윈도우 콘솔(cp949)에서 오류를 내지 않게 한다.
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    product, face = sys.argv[1], sys.argv[2]
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = load_config(ROOT / "configs" / "config.local.yaml")
    data = (ROOT / cfg["paths"]["data"]).resolve()
    models = (ROOT / cfg["paths"].get("models", "../vision-models")).resolve()
    train_one(data / "dataset" / product / face / "normal", models / product / face)


if __name__ == "__main__":
    main()
