"""검사 결과를 촬영 폴더 안의 result.json 으로 기록한다. (DB 서버가 정해지면 DB 저장을 더한다)"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path

log = logging.getLogger(__name__)


def write_record(
    folder: Path,
    product: str,
    human_result: str,
    defect_types: list[str],
    errors: dict[str, str],
    ai_result: str | None = None,
    ai_scores: dict[str, float] | None = None,
) -> Path:
    """한 번의 검사 기록을 folder/result.json 에 쓴다.

    human_result: 사람이 최종 확인한 결과 ("OK" 또는 "NG").
    ai_result: AI 판정 (모델이 없으면 None).
    ai_scores: 면별 AI 이상 점수.
    """
    if human_result not in ("OK", "NG"):
        raise ValueError("human_result 는 OK 또는 NG 여야 합니다")
    data = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "product": product,
        "ai_result": ai_result,
        "ai_scores": ai_scores or {},
        "human_result": human_result,
        "defect_types": defect_types if human_result == "NG" else [],
        "camera_errors": errors,
    }
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "result.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    log.info("기록 저장: %s", path)
    return path


def read_record(folder: Path) -> dict:
    """folder/result.json 을 읽는다."""
    return json.loads((folder / "result.json").read_text(encoding="utf-8"))
