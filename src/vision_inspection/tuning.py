"""쌓인 검사 기록으로 '임계값을 바꾸면 결과가 어떻게 달라질지' 계산한다. 화면 코드는 없다.

AI 전체 판정 = 어느 한 면이라도 (점수 >= 임계값) 이면 NG.
사람이 최종 확인한 OK/NG 를 정답으로 보고, 임계값 x 비율 로 다시 판정했을 때의
과검출(AI NG, 사람 OK)과 미검출(AI OK, 사람 NG)을 센다.
주의: 사람의 판정은 제품 전체에 대한 것이라 어느 면이 문제였는지는 알 수 없다.
그래서 한 제품의 모든 면 임계값에 같은 비율을 곱하는 방식만 다룬다.
"""
from __future__ import annotations

import json
import logging
import shutil
from pathlib import Path

log = logging.getLogger(__name__)

FACTORS = [round(0.6 + 0.1 * i, 1) for i in range(11)]  # 0.6 ~ 1.6 배
MIN_RECORDS = 30  # 이보다 적으면 결과를 믿기 어렵다고 알린다
MISSED_WEIGHT = 5  # 불량을 놓치는 것(미검출) 1건을 과검출 몇 건만큼 나쁘게 볼지


def usable_rows(rows: list[dict], product: str) -> list[dict]:
    """분석에 쓸 수 있는 기록만 고른다: 그 제품이고, 사람 판정과 면별 점수, 기록 당시 임계값이 있는 것."""
    out = []
    for r in rows:
        scores, models = r.get("scores") or {}, r.get("models") or {}
        if (r["product"] == product and r["human"] in ("OK", "NG") and scores
                and all(f in models for f in scores)):
            out.append(r)
    return out


def ai_says_ng(row: dict, factor: float) -> bool:
    """이 기록을 임계값 x factor 로 다시 판정하면 AI 가 NG 라고 할까?"""
    return any(score >= row["models"][face]["threshold"] * factor
               for face, score in row["scores"].items())


def simulate(rows: list[dict], factors: list[float] | None = None) -> list[dict]:
    """비율마다 과검출, 미검출, 합계를 센다. rows 는 usable_rows 의 결과."""
    results = []
    for k in factors or FACTORS:
        false_alarm = sum(1 for r in rows if ai_says_ng(r, k) and r["human"] == "OK")
        missed = sum(1 for r in rows if not ai_says_ng(r, k) and r["human"] == "NG")
        results.append({"factor": k, "false_alarm": false_alarm, "missed": missed,
                        "wrong": false_alarm + missed})
    return results


def recommend(results: list[dict]) -> float:
    """추천 비율: (미검출 x 5 + 과검출)이 가장 작은 것. 같으면 현재(1.0배)에 가까운 것.

    불량이 밖으로 나가는 것이 더 나쁘다고 보아 미검출에 5배 무게를 준다.
    하지만 미검출만 0으로 만들려고 임계값을 극단적으로 낮추면 정상이 전부 NG 가 되므로 둘을 함께 본다.
    """
    best = min(results, key=lambda r: (MISSED_WEIGHT * r["missed"] + r["false_alarm"],
                                       abs(r["factor"] - 1.0)))
    return best["factor"]


def latest_thresholds(rows: list[dict]) -> dict[str, float]:
    """가장 최근 기록에서 면별 임계값을 가져온다. (rows 는 최근 순)"""
    base: dict[str, float] = {}
    for r in rows:
        for face, m in r["models"].items():
            base.setdefault(face, float(m["threshold"]))
    return base


def apply_factor(models_dir: Path, product: str, base: dict[str, float], factor: float) -> int:
    """제품의 각 면 threshold.json 을 (기록된 임계값 x factor) 로 바꾼다. 바꾼 면의 수를 돌려준다.

    바꾸기 전 파일은 threshold.json.bak 로 남긴다.
    """
    changed = 0
    for face, thr in base.items():
        path = models_dir / product / face / "threshold.json"
        if not path.exists():
            continue
        shutil.copy2(path, path.with_name("threshold.json.bak"))
        path.write_text(json.dumps({"threshold": thr * factor}), encoding="utf-8")
        log.info("임계값 변경: %s/%s %.2f -> %.2f", product, face, thr, thr * factor)
        changed += 1
    return changed
