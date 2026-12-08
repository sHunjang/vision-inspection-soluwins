"""번호 스티커 칸 비교 테스트: 가짜 스티커 그림으로 바뀜/없음을 잡는지 본다."""
import cv2
import numpy as np

from vision_inspection.heatmap import overlay_result
from vision_inspection.judge import FaceResult
from vision_inspection.slots import SlotChecker, calibrate, save_slots, slot_boxes

ROWS = [{"label": "아랫줄", "roi": [0.1, 0.4, 0.9, 0.6], "count": 8}]
W, H = 800, 400


def make_frame() -> np.ndarray:
    """칸마다 다른 숫자가 적힌 스티커 줄을 그린다."""
    img = np.full((H, W, 3), 90, np.uint8)
    for i, (x0, y0, x1, y1) in enumerate(slot_boxes(ROWS[0])):
        a, b = (round(x0 * W) + 3, round(y0 * H) + 3), (round(x1 * W) - 3, round(y1 * H) - 3)
        cv2.rectangle(img, a, b, (230, 230, 230), -1)
        cv2.putText(img, str(i * 7 + 3), (a[0] + 4, b[1] - 12), cv2.FONT_HERSHEY_SIMPLEX,
                    0.9, (20, 20, 20), 2)
    return img


def cell(i: int) -> tuple[int, int, int, int]:
    x0, y0, x1, y1 = slot_boxes(ROWS[0])[i]
    return round(x0 * W), round(y0 * H), round(x1 * W), round(y1 * H)


def checker(tmp_path, normals) -> SlotChecker:
    ref = make_frame()
    save_slots(tmp_path, ROWS, ref, calibrate(ref, normals, ROWS))
    c = SlotChecker.load(tmp_path)
    assert c is not None
    return c


def shifted(img, dx, dy):
    return cv2.warpAffine(img, np.float32([[1, 0, dx], [0, 1, dy]]), (W, H),
                          borderMode=cv2.BORDER_REPLICATE)


def test_normal_and_small_shift_pass(tmp_path):
    c = checker(tmp_path, [shifted(make_frame(), 2, 1), shifted(make_frame(), -2, 2)])
    assert c.check(make_frame()) == []
    assert c.check(shifted(make_frame(), 2, -1)) == []


def test_swapped_numbers_found(tmp_path):
    c = checker(tmp_path, [shifted(make_frame(), 2, 1)])
    img = make_frame()
    a, b = cell(2), cell(5)
    pa, pb = img[a[1]:a[3], a[0]:a[2]].copy(), img[b[1]:b[3], b[0]:b[2]].copy()
    img[a[1]:a[3], a[0]:a[2]], img[b[1]:b[3], b[0]:b[2]] = pb, pa
    assert sorted(f.index for f in c.check(img)) == [3, 6]


def test_missing_sticker_found(tmp_path):
    c = checker(tmp_path, [])
    img = make_frame()
    x0, y0, x1, y1 = cell(4)
    img[y0:y1, x0:x1] = (90, 90, 90)
    found = c.check(img)
    assert [f.index for f in found] == [5] and found[0].label == "아랫줄 5번"


def test_no_config_means_no_check(tmp_path):
    assert SlotChecker.load(tmp_path) is None


def test_broken_config_is_ignored(tmp_path):
    (tmp_path / "slots.json").write_text("{깨짐", encoding="utf-8")
    assert SlotChecker.load(tmp_path) is None


def test_overlay_draws_failed_slot_without_map(tmp_path):
    c = checker(tmp_path, [])
    img = make_frame()
    x0, y0, x1, y1 = cell(1)
    img[y0:y1, x0:x1] = (90, 90, 90)
    r = FaceResult(1.0, "NG", 0.1, 10.0, slot_failures=c.check(img))
    out = overlay_result(img, r)
    assert out is not None and (out[:, :, 2] > 200).any() and not np.array_equal(out, img)
    assert overlay_result(img, FaceResult(1.0, "OK", 0.1, 10.0)) is None


def test_face_judge_ng_when_slot_fails(tmp_path):
    from tests.test_judge import make_model
    from vision_inspection.judge import FaceJudge

    folder = tmp_path / "m"
    make_model(folder, threshold=1000.0)  # 점수로는 절대 NG 가 되지 않는 모델
    save_slots(folder, ROWS, make_frame(), 0.8)
    fj = FaceJudge(folder)
    assert fj.judge(make_frame()).result == "OK"
    img = make_frame()
    x0, y0, x1, y1 = cell(3)
    img[y0:y1, x0:x1] = (90, 90, 90)
    r = fj.judge(img)
    assert r.result == "NG" and [f.index for f in r.slot_failures] == [4]
