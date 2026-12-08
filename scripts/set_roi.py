"""사진 위에 마우스로 검사 영역을 그려서 configs/roi.local.yaml 에 저장한다. (개발 PC에서 사용)

실행 예: python scripts/set_roi.py 제품A front
  1) 그 면의 정상 사진 한 장이 창에 뜬다.
  2) 마우스로 검사할 영역을 드래그해서 그리고 Enter(또는 Space)를 누른다. (취소: c)
  3) 위치 보정을 쓸지 묻는다. (제품이 몇 픽셀씩 어긋나는 경우에 y)
저장한 설정은 다음 번 scripts/train_model.py 학습 때 모델에 함께 들어간다.
"""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from vision_inspection.config import load_config
from vision_inspection.preprocess import Roi


def main() -> None:
    """정상 사진 한 장을 보여 주고, 그린 영역을 비율로 바꿔 저장한다."""
    if len(sys.argv) != 3:
        sys.exit("사용법: python scripts/set_roi.py <제품명> <면>")
    product, face = sys.argv[1:]
    cfg = load_config(ROOT / "configs" / "config.local.yaml")
    folder = (ROOT / cfg["paths"]["data"]).resolve() / "dataset" / product / face / "normal"
    photos = sorted(folder.glob("*.jpg"))
    if not photos:
        sys.exit(f"정상 사진이 없습니다: {folder}\n먼저 scripts/prepare_dataset.py 를 실행하세요.")
    img = cv2.imdecode(np.fromfile(str(photos[0]), np.uint8), cv2.IMREAD_COLOR)
    h, w = img.shape[:2]
    scale = min(1.0, 1100 / max(w, h))
    view = cv2.resize(img, (round(w * scale), round(h * scale)))
    x, y, bw, bh = cv2.selectROI("검사 영역: 드래그 후 Enter (취소 c)", view, showCrosshair=False)
    cv2.destroyAllWindows()
    if bw == 0 or bh == 0:
        sys.exit("영역을 그리지 않아 저장하지 않았습니다.")
    vh, vw = view.shape[:2]
    roi = Roi.from_list([x / vw, y / vh, (x + bw) / vw, (y + bh) / vh])
    align = input("위치 보정을 쓸까요? 제품 위치가 조금씩 달라지면 y (기본 n): ").strip().lower() == "y"
    path = ROOT / "configs" / "roi.local.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
    data = data or {}
    data[face] = {"roi": [round(v, 4) for v in roi.to_list()], "align": align}
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    print(f"저장: {path}  ({face}: 영역 {data[face]['roi']}, 위치 보정 {'사용' if align else '안 함'})")
    print(f"다음: python scripts/train_model.py {product} {face}  (다시 학습해야 적용됩니다)")


if __name__ == "__main__":
    main()
