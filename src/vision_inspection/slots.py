"""번호 스티커 슬롯 비교: 스티커 줄을 칸(슬롯)으로 나눠 정상 기준 사진과 칸마다 비교한다.

이상 탐지 AI 는 '전체 모양'을 보기 때문에 번호 몇 개가 서로 바뀐 것을 놓칠 수 있다.
그래서 번호가 있는 부분만 칸 단위로 기준 사진과 겹쳐 보고, 모양이 다른 칸을 찾아낸다.
글자를 읽지는 않는다. (OCR 없이 OpenCV 만 쓴다.) 번호가 바뀌었거나, 스티커가 없거나,
엉뚱한 스티커가 붙었으면 그 칸의 모양이 기준과 달라지는 것을 이용한다.

설정(slots.json)은 모델 폴더에 두고, 기준 사진은 slots_reference.jpg 이다.
slots.json 예:
  {"rows": [{"label": "아랫줄", "roi": [0.06, 0.455, 0.895, 0.497], "count": 25}],
   "min_similarity": 0.7}
roi 는 위치 보정을 마친 사진 크기에 대한 비율(왼쪽, 위, 오른쪽, 아래), count 는 칸 수이다.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

log = logging.getLogger(__name__)

WORK_WIDTH = 1600      # 계산 속도를 위해 사진을 이 가로 크기로 줄여서 비교한다
SEARCH_X = 0.15        # 칸 가로 길이의 몇 %까지 좌우로 어긋나도 같은 칸으로 볼지
SEARCH_Y = 0.20        # 칸 세로 길이의 몇 %까지 상하로 어긋나도 같은 칸으로 볼지


@dataclass
class SlotFailure:
    """모양이 기준과 다른 칸 하나."""

    row: str                 # 줄 이름 (예: 아랫줄)
    index: int               # 줄 안에서 몇 번째 칸인지 (1부터, 왼쪽에서 오른쪽)
    similarity: float        # 기준과 닮은 정도 (1에 가까울수록 같음)
    box: tuple[float, float, float, float]   # 사진 크기에 대한 비율 (왼쪽, 위, 오른쪽, 아래)

    @property
    def label(self) -> str:
        """사람이 읽는 이름. 예: 아랫줄 9번"""
        return f"{self.row} {self.index}번"


def _gray_work(frame: np.ndarray) -> np.ndarray:
    h, w = frame.shape[:2]
    small = cv2.resize(frame, (WORK_WIDTH, max(round(h * WORK_WIDTH / w), 1)),
                       interpolation=cv2.INTER_AREA)
    return cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)


def slot_boxes(row: dict) -> list[tuple[float, float, float, float]]:
    """한 줄을 count 개의 칸으로 나눈 비율 좌표 목록."""
    x0, y0, x1, y1 = (float(v) for v in row["roi"])
    n = int(row["count"])
    if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1 and n >= 1):
        raise ValueError(f"슬롯 줄 설정이 올바르지 않습니다: {row}")
    step = (x1 - x0) / n
    return [(x0 + i * step, y0, x0 + (i + 1) * step, y1) for i in range(n)]


def slot_similarities(frame: np.ndarray, reference: np.ndarray, rows: list[dict]
                      ) -> list[tuple[str, int, float, tuple[float, float, float, float]]]:
    """모든 칸의 (줄 이름, 번호, 기준과 닮은 정도, 위치)를 돌려준다.

    칸마다 기준 사진의 그 칸을 틀로 삼아, 검사 사진의 같은 자리 주변(조금 넓게)에서 가장 잘 맞는
    위치의 정규화 상관값(-1~1)을 닮은 정도로 쓴다. 조금 어긋난 것은 같은 칸으로 인정한다.
    """
    test, ref = _gray_work(frame), _gray_work(reference)
    if test.shape != ref.shape:
        ref = cv2.resize(ref, (test.shape[1], test.shape[0]))
    h, w = test.shape
    out = []
    for row in rows:
        for i, (bx0, by0, bx1, by1) in enumerate(slot_boxes(row), start=1):
            x0, y0, x1, y1 = round(bx0 * w), round(by0 * h), round(bx1 * w), round(by1 * h)
            template = ref[y0:y1, x0:x1]
            mx, my = max(round((x1 - x0) * SEARCH_X), 1), max(round((y1 - y0) * SEARCH_Y), 1)
            window = test[max(y0 - my, 0):min(y1 + my, h), max(x0 - mx, 0):min(x1 + mx, w)]
            if template.size == 0 or window.shape[0] < template.shape[0] \
                    or window.shape[1] < template.shape[1] or template.std() < 1e-3:
                sim = 0.0
            else:
                sim = float(cv2.matchTemplate(window, template, cv2.TM_CCOEFF_NORMED).max())
            out.append((row["label"], i, sim, (bx0, by0, bx1, by1)))
    return out


class SlotChecker:
    """한 면의 번호 스티커 검사. 모델 폴더의 slots.json 과 slots_reference.jpg 로 만든다."""

    def __init__(self, rows: list[dict], reference: np.ndarray, min_similarity: float) -> None:
        self.rows, self.reference, self.min_similarity = rows, reference, min_similarity

    @classmethod
    def load(cls, model_dir: Path) -> SlotChecker | None:
        """설정이 없거나 읽을 수 없으면 None (그 면은 번호 검사를 하지 않는다)."""
        path = model_dir / "slots.json"
        if not path.exists():
            return None
        try:
            cfg = json.loads(path.read_text(encoding="utf-8"))
            rows = cfg["rows"]
            for r in rows:
                slot_boxes(r)  # 값 검사
            ref = cv2.imdecode(np.fromfile(str(model_dir / "slots_reference.jpg"), np.uint8),
                               cv2.IMREAD_COLOR)
            if ref is None:
                raise ValueError("slots_reference.jpg 를 읽을 수 없습니다")
            return cls(rows, ref, float(cfg["min_similarity"]))
        except (OSError, ValueError, KeyError) as e:
            log.error("slots.json 을 읽지 못해 번호 스티커 검사를 쓰지 않습니다: %s (%s)", path, e)
            return None

    def check(self, frame: np.ndarray) -> list[SlotFailure]:
        """기준과 모양이 다른 칸(닮은 정도가 min_similarity 미만)을 모두 돌려준다."""
        return [SlotFailure(label, i, sim, box)
                for label, i, sim, box in slot_similarities(frame, self.reference, self.rows)
                if sim < self.min_similarity]


def calibrate(reference: np.ndarray, normals: list[np.ndarray], rows: list[dict],
              margin: float = 0.03) -> float:
    """정상 사진들로 min_similarity 를 정한다: 정상에서 나온 가장 낮은 닮은 정도 - 여유(margin).

    정상 사진이 없으면 기본값 0.7. 결과는 0.5~0.95 안으로 제한한다.
    """
    if not normals:
        return 0.7
    low = min(s[2] for n in normals for s in slot_similarities(n, reference, rows))
    return round(min(max(low - margin, 0.5), 0.95), 3)


def save_slots(model_dir: Path, rows: list[dict], reference: np.ndarray,
               min_similarity: float) -> None:
    """slots.json 과 기준 사진(slots_reference.jpg)을 모델 폴더에 저장한다."""
    model_dir.mkdir(parents=True, exist_ok=True)
    (model_dir / "slots.json").write_text(
        json.dumps({"rows": rows, "min_similarity": min_similarity}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    ok, buf = cv2.imencode(".jpg", reference, [cv2.IMWRITE_JPEG_QUALITY, 95])
    if not ok:
        raise ValueError("기준 사진을 저장할 수 없습니다")
    (model_dir / "slots_reference.jpg").write_bytes(buf.tobytes())
