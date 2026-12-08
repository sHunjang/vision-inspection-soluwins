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
from vision_inspection.preprocess import Roi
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
    # configs/roi.local.yaml 에 이 면의 검사 영역/위치 보정 설정이 있으면 함께 학습한다.
    roi_cfg_path = ROOT / "configs" / "roi.local.yaml"
    face_cfg = (load_config(roi_cfg_path).get(face) or {}) if roi_cfg_path.exists() else {}
    roi = Roi.from_list(face_cfg["roi"]) if face_cfg.get("roi") else None
    align = bool(face_cfg.get("align", False))
    print(f"검사 영역: {roi.to_list() if roi else '사진 전체'}, 위치 보정: {'사용' if align else '안 함'}")
    train_one(data / "dataset" / product / face / "normal", models / product / face,
              roi=roi, align=align)


if __name__ == "__main__":
    main()
