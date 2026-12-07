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


def today_summary(capture_dir: Path, day: str | None = None, recent: int = 8) -> dict:
    """오늘(또는 day=YYYYMMDD) 검사 현황을 센다.

    돌려주는 값: total, ok, ng, mismatch(AI와 사람이 다른 건수), recent(최근 기록 목록).
    촬영 폴더 이름이 `YYYYMMDD_HHMMSS` 라는 점을 이용한다.
    """
    day = day or datetime.now().strftime("%Y%m%d")
    out = {"total": 0, "ok": 0, "ng": 0, "mismatch": 0, "recent": []}
    for rec_path in sorted(capture_dir.glob(f"{day}_*/result.json"), reverse=True):
        try:
            rec = json.loads(rec_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            log.warning("기록을 읽지 못해 건너뜀: %s", rec_path)
            continue
        human, ai = rec.get("human_result"), rec.get("ai_result")
        out["total"] += 1
        out["ok" if human == "OK" else "ng"] += 1
        if ai and ai != human:
            out["mismatch"] += 1
        if len(out["recent"]) < recent:
            out["recent"].append({
                "time": rec_path.parent.name[9:11] + ":" + rec_path.parent.name[11:13],
                "product": rec.get("product", ""), "human": human, "ai": ai,
            })
    return out


def read_record(folder: Path) -> dict:
    """folder/result.json 을 읽는다."""
    return json.loads((folder / "result.json").read_text(encoding="utf-8"))
