"""임계값 조정 계산 시험."""
import json

from vision_inspection.tuning import (
    FACTORS,
    apply_factor,
    latest_thresholds,
    recommend,
    simulate,
    usable_rows,
)


def row(product, human, score, thr=100.0, face="front"):
    return {"product": product, "human": human, "scores": {face: score},
            "models": {face: {"threshold": thr, "version": "x"}}}


def test_usable_rows_filters_missing_info():
    rows = [row("A", "OK", 50), row("B", "OK", 50),
            {"product": "A", "human": "OK", "scores": {}, "models": {}},          # 점수 없음
            {"product": "A", "human": "OK", "scores": {"front": 5}, "models": {}}]  # 임계값 기록 없음
    assert len(usable_rows(rows, "A")) == 1


def test_simulate_counts_false_alarm_and_missed():
    # 임계값 100: 정상 두 건(점수 90, 110), 불량 두 건(점수 130, 95)
    rows = [row("A", "OK", 90), row("A", "OK", 110), row("A", "NG", 130), row("A", "NG", 95)]
    by = {r["factor"]: r for r in simulate(rows)}
    assert (by[1.0]["false_alarm"], by[1.0]["missed"]) == (1, 1)    # 110 과검출, 95 미검출
    assert (by[1.2]["false_alarm"], by[1.2]["missed"]) == (0, 1)    # 기준 120: 95 만 놓침
    assert (by[1.4]["false_alarm"], by[1.4]["missed"]) == (0, 2)    # 기준 140: 둘 다 놓침
    assert (by[0.9]["false_alarm"], by[0.9]["missed"]) == (2, 0)    # 기준 90: 95 도 잡지만 90 도 NG 가 됨


def test_recommend_prefers_no_missed_then_fewer_false_alarms():
    rows = [row("A", "OK", 90), row("A", "OK", 110), row("A", "NG", 130), row("A", "NG", 95)]
    assert recommend(simulate(rows)) == 0.9


def test_any_face_over_threshold_means_ng():
    r = {"product": "A", "human": "NG", "scores": {"front": 10, "top": 200},
         "models": {"front": {"threshold": 100}, "top": {"threshold": 100}}}
    assert simulate([r], [1.0])[0]["missed"] == 0 and simulate([r], [2.5])[0]["missed"] == 1


def test_apply_factor_writes_and_backs_up(tmp_path):
    d = tmp_path / "A" / "front"
    d.mkdir(parents=True)
    (d / "threshold.json").write_text(json.dumps({"threshold": 100.0}))
    rows = [row("A", "OK", 50, 100.0)]
    assert apply_factor(tmp_path, "A", latest_thresholds(rows), 1.1) == 1
    assert abs(json.loads((d / "threshold.json").read_text())["threshold"] - 110.0) < 1e-9
    assert json.loads((d / "threshold.json.bak").read_text())["threshold"] == 100.0
    assert apply_factor(tmp_path, "A", {"top": 1.0}, 1.1) == 0     # 없는 면은 건너뜀
    assert 1.0 in FACTORS


def test_recommend_does_not_chase_zero_missed_at_any_cost():
    # 기준을 낮추면 미검출은 0 이 되지만 과검출이 폭증하는 경우: 극단으로 가지 않아야 한다
    results = [
        {"factor": 0.7, "false_alarm": 16, "missed": 0, "wrong": 16},
        {"factor": 0.9, "false_alarm": 2, "missed": 1, "wrong": 3},
        {"factor": 1.0, "false_alarm": 0, "missed": 3, "wrong": 3},
    ]
    assert recommend(results) == 0.9
