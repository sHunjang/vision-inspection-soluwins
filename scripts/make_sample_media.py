"""카메라 없이 프로그램을 시험해 볼 수 있게, docs 의 기판 사진으로 가짜 카메라 영상을 만든다.

실행: python scripts/make_sample_media.py
만들어지는 것:
  ../vision-data/_sample/<면>.avi           (면마다 영상 파일 1개)
  ../vision-data/_sample/front_defect.avi   (앞면에 검은 얼룩이 있는 '불량' 영상)
  configs/config.sample.local.yaml          (정상 샘플 설정. Git 제외)
  configs/config.sample_defect.local.yaml   (앞면만 불량 영상으로 바꾼 설정. Git 제외)
시험 실행: python scripts/run_app.py configs/config.sample.local.yaml
불량 시험: python scripts/run_app.py configs/config.sample_defect.local.yaml
"""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from vision_inspection.multi_camera import FACES

SIZE = (640, 480)

CONFIG_TAIL = (
    'paths:\n  data: "../vision-data/_sample_capture"\n'
    '  models: "../vision-models"\n  logs: "../vision-logs"\n'
    "products: [poc, 제품A]\n"
    "defect_types: [스티커 빠짐, 스티커 위치 어긋남, 번호 순서 뒤바뀜, 나사 빠짐/풀림, 납땜 이상, 기판 이상, 기타]\n"
)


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


def add_defect(photo: np.ndarray) -> np.ndarray:
    """사진 위쪽에 검은 얼룩을 그려서 '불량'처럼 만든다. (스티커가 빠지거나 오염된 상황 흉내)"""
    bad = photo.copy()
    h, w = bad.shape[:2]
    bad[h // 3 : h // 3 + h // 8, w // 4 : w // 2] = 0
    return bad


def write_config(name: str, note: str, lines: list[str]) -> Path:
    """시험용 설정 파일을 만든다."""
    head = f"# 카메라 없이 시험하는 설정: {note} (make_sample_media.py 가 만듦, Git 제외)\ncameras:\n"
    path = ROOT / "configs" / name
    path.write_text(head + "\n".join(lines) + "\n" + CONFIG_TAIL, encoding="utf-8")
    return path


def main() -> None:
    """면마다 영상 파일과 시험용 설정 파일(정상, 앞면 불량)을 만든다."""
    photos = sorted((ROOT / "docs").glob("KakaoTalk_*.jpg"))
    if not photos:
        sys.exit("docs 폴더에 KakaoTalk_*.jpg 샘플 사진이 없습니다.")
    out = (ROOT.parent / "vision-data" / "_sample").resolve()
    out.mkdir(parents=True, exist_ok=True)
    normal, defect = [], []
    for i, face in enumerate(FACES):
        photo = cv2.imdecode(np.fromfile(str(photos[i % len(photos)]), np.uint8), cv2.IMREAD_COLOR)
        path = out / f"{face}.avi"
        write_video(photo, path)
        normal.append(f'  {face}: "{path.as_posix()}"')
        if face == "front":
            bad_path = out / "front_defect.avi"
            write_video(add_defect(photo), bad_path)
            defect.append(f'  {face}: "{bad_path.as_posix()}"')
        else:
            defect.append(f'  {face}: "{path.as_posix()}"')
    write_config("config.sample.local.yaml", "정상 샘플", normal)
    write_config("config.sample_defect.local.yaml", "앞면 불량 샘플", defect)
    print(f"가짜 카메라 영상: {out}")
    print("정상 시험: python scripts/run_app.py configs/config.sample.local.yaml")
    print("불량 시험: python scripts/run_app.py configs/config.sample_defect.local.yaml")


if __name__ == "__main__":
    main()
