"""불량 유형 기본 목록. DB의 defect_types 표(001_init.sql)에 넣는 임시 값과 같다.

현장 확인 후 DB와 함께 고친다. 이력 화면(3-6)부터는 DB에서 읽어오도록 바꿀 예정이다.
"""

from __future__ import annotations

DEFAULT_DEFECT_TYPES: tuple[tuple[str, str], ...] = (
    ("sticker_missing", "스티커 없음"),
    ("sticker_position", "스티커 위치 불량"),
    ("solder", "납땜 불량"),
    ("screw_missing", "나사 없음"),
    ("other", "기타"),
)
