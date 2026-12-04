"""개발과 테스트용 샘플 이미지를 만든다. (PCB 비슷한 그림: 기판, 칩, 나사 구멍, 스티커)

실제 제품 사진이 아니다. 카메라 없이 화면과 저장 흐름을 확인하기 위한 가짜 그림이다.
같은 seed 이면 같은 그림이 나온다.
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from vision_inspection.domain.models import NUM_FACES

DEFAULT_SIZE = (360, 640)  # (높이, 너비)


def _rand(rng: np.random.Generator, low: int, high: int) -> int:
    """low 이상 high 미만의 정수. 범위가 비었으면(작은 이미지) low 를 돌려준다."""
    return int(rng.integers(low, high)) if high > low else low


def make_sample_image(face: int, index: int, size: tuple[int, int] = DEFAULT_SIZE, seed: int = 0) -> np.ndarray:
    """면 번호와 순번으로 구별되는 가짜 PCB 그림 1장을 만든다. 부품 크기는 이미지 크기에 비례한다."""
    height, width = size
    scale = min(height / DEFAULT_SIZE[0], width / DEFAULT_SIZE[1])  # 기본 크기 대비 비율
    rng = np.random.default_rng([seed, face, index])
    image = np.full((height, width, 3), (60, 90, 40), dtype=np.uint8)  # 녹색 기판

    margin = max(1, int(10 * scale))
    for _ in range(_rand(rng, 8, 14)):  # 칩과 부품
        w = max(2, int(_rand(rng, 20, 70) * scale))
        h = max(2, int(_rand(rng, 12, 40) * scale))
        x = _rand(rng, margin, width - w - margin)
        y = _rand(rng, margin, height - h - margin)
        shade = _rand(rng, 20, 70)
        cv2.rectangle(image, (x, y), (x + w, y + h), (shade, shade, shade), -1)
        cv2.rectangle(image, (x, y), (x + w, y + h), (150, 170, 190), 1)

    inset, outer, inner = max(2, int(24 * scale)), max(2, int(10 * scale)), max(1, int(4 * scale))
    for cx, cy in ((inset, inset), (width - inset, inset), (inset, height - inset), (width - inset, height - inset)):  # 나사 구멍
        cv2.circle(image, (cx, cy), outer, (200, 200, 200), 2)
        cv2.circle(image, (cx, cy), inner, (30, 30, 30), -1)

    sticker_w, sticker_h = max(4, int(90 * scale)), max(3, int(50 * scale))  # 스티커 (위치가 조금씩 다름)
    sx = _rand(rng, width // 3, width // 2)
    sy = _rand(rng, height // 3, height // 2)
    cv2.rectangle(image, (sx, sy), (sx + sticker_w, sy + sticker_h), (235, 235, 235), -1)
    if scale >= 0.5:  # 너무 작은 그림에는 글자를 넣지 않는다
        cv2.putText(image, f"F{face}-{index:03d}", (sx + 6, sy + int(32 * scale)), cv2.FONT_HERSHEY_SIMPLEX, 0.6 * scale, (20, 20, 20), 1, cv2.LINE_AA)

    noise = rng.integers(-6, 7, size=image.shape, dtype=np.int16)  # 약간의 잡음
    return np.clip(image.astype(np.int16) + noise, 0, 255).astype(np.uint8)


def write_sample_media(out_dir: Path, count: int = 5, size: tuple[int, int] = DEFAULT_SIZE, seed: int = 0) -> list[Path]:
    """out_dir/face1 ~ face5 폴더에 샘플 이미지를 count 장씩 만든다. 만든 파일 목록을 돌려준다."""
    if count < 1:
        raise ValueError(f"count 는 1 이상이어야 합니다: {count}")
    written: list[Path] = []
    for face in range(1, NUM_FACES + 1):
        folder = out_dir / f"face{face}"
        folder.mkdir(parents=True, exist_ok=True)
        for index in range(count):
            ok, encoded = cv2.imencode(".jpg", make_sample_image(face, index, size, seed))
            if not ok:
                raise RuntimeError(f"샘플 이미지를 JPEG 로 변환하지 못했습니다 (면 {face}, 순번 {index})")
            path = folder / f"sample_{index:03d}.jpg"
            path.write_bytes(encoded.tobytes())  # 한글 경로에서도 되도록 직접 쓴다
            written.append(path)
    return written
