"""저장된 검사 기록(촬영 폴더의 result.json)을 조건에 맞게 찾아 준다. 화면 코드는 없다."""
from __future__ import annotations

import json
import logging
from datetime import date
from pathlib import Path

log = logging.getLogger(__name__)

MAX_ROWS = 500  # 한 번에 보여 줄 최대 건수 (너무 많으면 화면이 느려진다)


def load_history(
    capture_dir: Path,
    start: date,
    end: date,
    product: str = "",
    human: str = "",
    mismatch_only: bool = False,
    limit: int = MAX_ROWS,
) -> list[dict]:
    """start~end(포함) 사이의 검사 기록을 최근 순으로 돌려준다.

    product: 제품명에 이 글자가 들어 있는 것만 (비우면 전부).
    human: "OK" 또는 "NG" 만 (비우면 전부).
    mismatch_only: AI와 사람의 판정이 다른 것만.
    """
    lo, hi = start.strftime("%Y%m%d"), end.strftime("%Y%m%d")
    rows: list[dict] = []
    # 폴더 이름(YYYYMMDD_HHMMSS)으로 날짜를 먼저 걸러서 json 을 최소한만 읽는다.
    folders = sorted((p.parent for p in capture_dir.glob("*/result.json")
                      if lo <= p.parent.name[:8] <= hi), reverse=True)
    for folder in folders:
        try:
            rec = json.loads((folder / "result.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            log.warning("기록을 읽지 못해 건너뜀: %s", folder)
            continue
        ai, hm = rec.get("ai_result"), rec.get("human_result")
        if product and product.lower() not in rec.get("product", "").lower():
            continue
        if human and hm != human:
            continue
        if mismatch_only and not (ai and ai != hm):
            continue
        n = folder.name
        rows.append({
            "folder": folder,
            "time": f"{n[0:4]}-{n[4:6]}-{n[6:8]} {n[9:11]}:{n[11:13]}:{n[13:15]}",
            "product": rec.get("product", ""),
            "ai": ai,
            "human": hm,
            "defects": rec.get("defect_types", []),
            "scores": rec.get("ai_scores", {}),
            "models": rec.get("ai_models", {}),
            "quality": rec.get("quality_issues", {}),
            "errors": rec.get("camera_errors", {}),
        })
        if len(rows) >= limit:
            break
    return rows


def face_images(folder: Path, faces: tuple[str, ...]) -> dict[str, tuple[Path, bool]]:
    """한 건의 면별 사진 경로를 돌려준다. (경로, 히트맵 여부). 히트맵이 있으면 그것을 우선한다."""
    out: dict[str, tuple[Path, bool]] = {}
    for face in faces:
        heat = folder / f"{face}_heatmap.jpg"
        plain = folder / f"{face}.jpg"
        if heat.exists():
            out[face] = (heat, True)
        elif plain.exists():
            out[face] = (plain, False)
    return out


CSV_HEADERS = ["검사 시각", "제품", "AI 결과", "사람 결과", "AI와 다름", "불량 유형",
               "카메라 오류", "사진 폴더"]


def export_csv(rows: list[dict], path: Path) -> int:
    """조회한 기록을 CSV 로 저장하고 저장한 건수를 돌려준다.

    엑셀에서 한글이 깨지지 않도록 utf-8-sig(BOM 있는 UTF-8)로 쓴다.
    """
    import csv

    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(CSV_HEADERS)
        for r in rows:
            diff = "예" if r["ai"] and r["ai"] != r["human"] else ""
            w.writerow([r["time"], r["product"], r["ai"] or "", r["human"] or "", diff,
                        "; ".join(r["defects"]), "; ".join(r["errors"]), str(r["folder"])])
    log.info("CSV 저장: %s (%d건)", path, len(rows))
    return len(rows)


def defect_stats(rows: list[dict]) -> list[tuple[str, int]]:
    """불량 유형별 건수를 많은 순서로 돌려준다. (사람이 NG 로 확인한 기록만 센다)"""
    from collections import Counter

    count: Counter = Counter()
    for r in rows:
        if r["human"] == "NG":
            count.update(r["defects"] or ["미분류"])
    return count.most_common()
