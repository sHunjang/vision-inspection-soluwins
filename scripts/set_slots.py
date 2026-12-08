"""번호 스티커 줄을 지정하고 기준을 만든다. (개발 PC에서 사용)

실행 예: python scripts/set_slots.py 제품A front
  1) 정상 사진 한 장이 뜬다. 스티커 줄 하나를 드래그해서 Enter 를 누른다.
  2) 그 줄의 칸 수를 입력한다. (번호 스티커 하나 = 칸 하나)
  3) 줄이 더 있으면 반복하고, 끝나면 줄을 그리지 않고 Esc/c 를 누른다.
  4) 정상 사진 전체와 비교해 합격 기준(min_similarity)을 자동으로 정하고 모델 폴더에 저장한다.
모델 폴더(..\\vision-models\\<제품>\\<면>\\)에 slots.json 이 생기면 다음 검사부터 적용된다.
모델을 다시 학습할 필요는 없다. (위치 보정을 쓰는 면은 먼저 학습해 두어야 같은 보정을 쓴다.)
"""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from vision_inspection.config import load_config
from vision_inspection.preprocess import Preprocess
from vision_inspection.slots import calibrate, save_slots


def _read(path: Path) -> np.ndarray:
    return cv2.imdecode(np.fromfile(str(path), np.uint8), cv2.IMREAD_COLOR)


def main() -> None:
    """줄을 지정받고, 정상 사진으로 기준을 만들어 저장한다."""
    if len(sys.argv) != 3:
        sys.exit("사용법: python scripts/set_slots.py <제품명> <면>")
    product, face = sys.argv[1:]
    cfg = load_config(ROOT / "configs" / "config.local.yaml")
    folder = (ROOT / cfg["paths"]["data"]).resolve() / "dataset" / product / face / "normal"
    model_dir = (ROOT / cfg["paths"]["models"]).resolve() / product / face
    photos = sorted(folder.glob("*.jpg"))
    if not photos:
        sys.exit(f"정상 사진이 없습니다: {folder}\n먼저 scripts/prepare_dataset.py 를 실행하세요.")
    pre = Preprocess.load(model_dir)

    def prepare(path: Path) -> np.ndarray:
        img = _read(path)
        return pre.apply(img)[0] if pre is not None else img

    reference = prepare(photos[0])
    h, w = reference.shape[:2]
    scale = min(1.0, 1500 / max(w, h))
    view = cv2.resize(reference, (round(w * scale), round(h * scale)))
    vh, vw = view.shape[:2]
    rows: list[dict] = []
    names = ["윗줄", "아랫줄", "셋째줄", "넷째줄"]
    while len(rows) < len(names):
        title = f"{names[len(rows)]}: 스티커 줄을 드래그 후 Enter (끝내기 c)"
        x, y, bw, bh = cv2.selectROI(title, view, showCrosshair=False)
        cv2.destroyAllWindows()
        if bw == 0 or bh == 0:
            break
        count = int(input(f"{names[len(rows)]}의 칸(스티커) 수: "))
        rows.append({"label": names[len(rows)], "count": count,
                     "roi": [round(v, 4) for v in (x / vw, y / vh, (x + bw) / vw, (y + bh) / vh)]})
    if not rows:
        sys.exit("줄을 지정하지 않아 저장하지 않았습니다.")
    normals = [prepare(p) for p in photos[1:]]
    min_sim = calibrate(reference, normals, rows)
    save_slots(model_dir, rows, reference, min_sim)
    print(f"저장: {model_dir}  (줄 {len(rows)}개, 정상 사진 {len(normals)}장으로 합격 기준 {min_sim})")
    if len(normals) < 10:
        print("정상 사진이 적어서 기준이 느슨하거나 엄격할 수 있습니다. 사진이 쌓이면 다시 실행하세요.")


if __name__ == "__main__":
    main()
