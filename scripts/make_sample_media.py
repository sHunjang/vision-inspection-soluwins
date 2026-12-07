"""카메라 없이 프로그램을 시험해 볼 수 있게, docs 의 기판 사진으로 가짜 카메라 영상을 만든다.

실행: python scripts/make_sample_media.py
만들어지는 것:
  ..\vision-data\\_sample\\<면>.avi        (면마다 영상 파일 1개)
  configs\\config.sample.local.yaml      (영상 파일을 카메라로 쓰는 설정. Git 제외)
시험 실행: python scripts/run_app.py configs/config.sample.local.yaml
"""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from vision_inspection.multi_camera import FACES

# 면 -> 쓸 사진 (docs 의 KakaoTalk 사진을 번호순으로 돌려 쓴다)
SIZE = (640, 480)


def write_video(photo: np.ndarray, path: Path, seconds: int = 3, fps: int = 10) -> None:
    """사진 한 장을 조금씩 흔들리게 해서 짧은 영상으로 만든다. (진짜 카메라처럼 프레임이 계속 바뀌게)"""
    img = cv2.resize(photo, SIZE)
    w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), fps, SIZE)
    rng = np.random.default_rng(0)
    for _ in range(seconds * fps):
        m = np.float32([[1, 0, rng.integers(-3, 4)], [0, 1, rng.integers(-3, 4)]])
        frame = cv2.warpAffine(img, m, SIZE, borderMode=cv2.BORDER_REPLICATE)
        w.write(cv2.convertScaleAbs(frame, alpha=rng.uniform(0.97, 1.03)))
    w.release()


def main() -> None:
    """면마다 영상 파일과 시험용 설정 파일을 만든다."""
    photos = sorted((ROOT / "docs").glob("KakaoTalk_*.jpg"))
    if not photos:
        sys.exit("docs 폴더에 KakaoTalk_*.jpg 샘플 사진이 없습니다.")
    out = (ROOT.parent / "vision-data" / "_sample").resolve()
    out.mkdir(parents=True, exist_ok=True)
    lines = []
    for i, face in enumerate(FACES):
        photo = cv2.imdecode(np.fromfile(str(photos[i % len(photos)]), np.uint8), cv2.IMREAD_COLOR)
        path = out / f"{face}.avi"
        write_video(photo, path)
        lines.append(f'  {face}: "{path.as_posix()}"')
    cfg = (
        "# 카메라 없이 시험하는 설정 (make_sample_media.py 가 만듦, Git 제외)\n"
        "cameras:\n" + "\n".join(lines) + "\n"
        'paths:\n  data: "../vision-data/_sample_capture"\n'
        '  models: "../vision-models"\n  logs: "../vision-logs"\n'
        "products: [poc, 제품A]\n"
        "defect_types: [스티커 빠짐, 스티커 위치 어긋남, 번호 순서 뒤바뀜, 나사 빠짐/풀림, 납땜 이상, 기판 이상, 기타]\n"
    )
    target = ROOT / "configs" / "config.sample.local.yaml"
    target.write_text(cfg, encoding="utf-8")
    print(f"가짜 카메라 영상 {len(FACES)}개: {out}")
    print(f"설정 파일: {target}")
    print("실행: python scripts/run_app.py configs/config.sample.local.yaml")


if __name__ == "__main__":
    main()
