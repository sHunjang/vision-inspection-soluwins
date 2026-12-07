"""데이터셋 정리 시험."""
from vision_inspection.dataset import build_dataset
from vision_inspection.records import write_record


def make(cap, name, product, result, types, faces=("front", "top")):
    folder = cap / name
    folder.mkdir(parents=True)
    for f in faces:
        (folder / f"{f}.jpg").write_bytes(b"x")
    write_record(folder, product, result, types, {})


def test_split_normal_and_abnormal(tmp_path):
    cap, ds = tmp_path / "cap", tmp_path / "ds"
    make(cap, "t1", "제품A", "OK", [])
    make(cap, "t2", "제품A", "NG", ["납땜 이상", "기판 이상"])
    build_dataset(cap, ds)
    assert (ds / "제품A" / "front" / "normal" / "t1.jpg").exists()
    assert (ds / "제품A" / "top" / "abnormal" / "납땜 이상" / "t2.jpg").exists()
    assert (ds / "제품A" / "top" / "abnormal" / "기판 이상" / "t2.jpg").exists()


def test_missing_face_skipped_and_rerun_is_safe(tmp_path):
    cap, ds = tmp_path / "cap", tmp_path / "ds"
    make(cap, "t1", "제품A", "OK", [], faces=("front",))
    first = build_dataset(cap, ds)
    second = build_dataset(cap, ds)
    assert sum(first.values()) == 1 and sum(second.values()) == 0
    assert not (ds / "제품A" / "top").exists()
