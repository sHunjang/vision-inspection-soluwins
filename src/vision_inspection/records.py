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
    ai_models: dict[str, dict] | None = None,
    quality_issues: dict[str, str] | None = None,
) -> Path:
    """한 번의 검사 기록을 folder/result.json 에 쓴다.

    human_result: 사람이 최종 확인한 결과 ("OK" 또는 "NG").
    ai_result: AI 판정 (모델이 없으면 None).
    ai_scores: 면별 AI 이상 점수.
    quality_issues: 사진 품질 문제가 있어 AI 판정에서 뺀 면 {면: 이유}.
    ai_models: 면별로 판정에 쓴 모델 {"version": 식별 코드, "threshold": 임계값}.
    """
    if human_result not in ("OK", "NG"):
        raise ValueError("human_result 는 OK 또는 NG 여야 합니다")
    data = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "product": product,
        "ai_result": ai_result,
        "ai_scores": ai_scores or {},
        "ai_models": ai_models or {},
        "quality_issues": quality_issues or {},
        "human_result": human_result,
        "defect_types": defect_types if human_result == "NG" else [],
        "camera_errors": errors,
    }
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "result.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    log.info("기록 저장: %s", path)
    return path


def _summary(capture_dir: Path, pattern: str, recent: int = 8) -> dict:
    """pattern 에 맞는 촬영 폴더들의 검사 현황을 센다. (폴더 이름은 `YYYYMMDD_HHMMSS`)"""
    out = {"total": 0, "ok": 0, "ng": 0, "mismatch": 0, "recent": []}
    for rec_path in sorted(capture_dir.glob(f"{pattern}/result.json"), reverse=True):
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
            name = rec_path.parent.name
            out["recent"].append({
                "time": name[9:11] + ":" + name[11:13], "date": name[4:6] + "/" + name[6:8],
                "product": rec.get("product", ""), "human": human, "ai": ai,
            })
    return out


def today_summary(capture_dir: Path, day: str | None = None, recent: int = 8) -> dict:
    """오늘(또는 day=YYYYMMDD) 검사 현황: total, ok, ng, mismatch(AI와 사람이 다른 건수), recent."""
    day = day or datetime.now().strftime("%Y%m%d")
    return _summary(capture_dir, f"{day}_*", recent)


def month_summary(capture_dir: Path, month: str | None = None) -> dict:
    """이번 달(또는 month=YYYYMM) 검사 현황. 항목은 today_summary 와 같다."""
    month = month or datetime.now().strftime("%Y%m")
    return _summary(capture_dir, f"{month}??_*")


def read_record(folder: Path) -> dict:
    """folder/result.json 을 읽는다."""
    return json.loads((folder / "result.json").read_text(encoding="utf-8"))
