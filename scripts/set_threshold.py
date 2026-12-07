"""한 제품, 한 면의 임계값을 정해 threshold.json 으로 저장한다.

실행 예: python scripts/set_threshold.py 제품A front
정상 사진 점수와(있으면) 불량 사진 점수를 보여 주고, 둘이 겹치는지 알려 준다.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from vision_inspection.config import load_config
from vision_inspection.judge import FaceJudge, choose_threshold


def scores(judge: FaceJudge, folder: Path) -> list[float]:
    """폴더의 모든 jpg 점수를 구한다."""
    out = []
    for p in sorted(folder.rglob("*.jpg")):
        img = cv2.imdecode(np.fromfile(str(p), np.uint8), cv2.IMREAD_COLOR)
        out.append(judge.score(img))
    return out


def main() -> None:
    """정상/불량 사진 점수를 비교해 임계값을 저장한다."""
    if len(sys.argv) != 3:
        sys.exit("사용법: python scripts/set_threshold.py <제품명> <면>")
    sys.stdout.reconfigure(encoding="utf-8")
    product, face = sys.argv[1:]
    cfg = load_config(ROOT / "configs" / "config.local.yaml")
    data = (ROOT / cfg["paths"]["data"]).resolve() / "dataset" / product / face
    mdir = (ROOT / cfg["paths"].get("models", "../vision-models")).resolve() / product / face
    # 임계값 파일이 아직 없으니 임시로 아주 큰 값을 넣어 점수만 계산한다.
    (mdir / "threshold.json").write_text('{"threshold": 1e9}', encoding="utf-8")
    judge = FaceJudge(mdir)
    normal = scores(judge, data / "normal")
    abnormal = scores(judge, data / "abnormal") if (data / "abnormal").exists() else []
    th = choose_threshold(normal, abnormal or None)
    print(f"정상 {len(normal)}장: {min(normal):.1f} ~ {max(normal):.1f}")
    if abnormal:
        print(f"불량 {len(abnormal)}장: {min(abnormal):.1f} ~ {max(abnormal):.1f}")
        if min(abnormal) <= max(normal):
            print("주의: 정상과 불량 점수가 겹칩니다. 이 면은 AI로 구별이 어려울 수 있습니다.")
    else:
        print("불량 사진이 없어 임시값(정상 최고점 x 1.3)을 씁니다. 불량 사진이 생기면 다시 실행하세요.")
    (mdir / "threshold.json").write_text(
        json.dumps({"threshold": th}, ensure_ascii=False), encoding="utf-8")
    print(f"임계값 {th:.1f} 저장")


if __name__ == "__main__":
    main()
