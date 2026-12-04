"""dataset/ 테스트: manifest 읽기, 품질 검사, 학습용 폴더 만들기."""

from __future__ import annotations

import csv
import uuid
from pathlib import Path

import cv2
import numpy as np
import pytest
from fakes import NOW

from vision_inspection.camera.sample_media import make_sample_image
from vision_inspection.dataset.build import (
    MIN_TRAIN_RECOMMENDED,
    BuildOptions,
    build_dataset,
    split_of,
)
from vision_inspection.dataset.manifest import DatasetError, read_manifest
from vision_inspection.dataset.quality import (
    PROBLEM_BLURRY,
    PROBLEM_BRIGHT,
    PROBLEM_DARK,
    PROBLEM_DUPLICATE,
    PROBLEM_SIZE,
    PROBLEM_UNREADABLE,
    QualityLimits,
    assess_image,
)
from vision_inspection.domain.usb import ExportRow
from vision_inspection.storage.usb_export import UsbExporter

SIZE = (160, 120)


def _write(path: Path, image: np.ndarray) -> None:
    """이미지를 JPEG 로 쓴다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    ok, buf = cv2.imencode(".jpg", image)
    assert ok
    path.write_bytes(buf.tobytes())


def _good(face: int, n: int) -> np.ndarray:
    """품질에 문제 없는 샘플 이미지."""
    return make_sample_image(face, n, size=SIZE, seed=n)


class Export:
    """테스트용 내보내기 폴더(manifest.csv + images/)를 만든다."""

    def __init__(self, root: Path) -> None:
        """root 아래에 만든다."""
        self.root = root
        self.rows: list[ExportRow] = []

    def add(self, face: int, product: str, human: str, defect: str = "", image: np.ndarray | None = None, name: str | None = None) -> str:
        """이미지 1장과 manifest 한 줄을 추가하고 검사 ID 를 돌려준다."""
        iid = str(uuid.uuid4())
        rel = name or f"2026-12-04/{product}/{iid[:8]}/f{face}.jpg"
        _write(self.root / "images" / rel, image if image is not None else _good(face, len(self.rows)))
        self.rows.append(ExportRow(iid, product, NOW, face, rel, human, defect, "", ""))
        return iid

    def finish(self) -> Path:
        """manifest.csv 를 쓰고 폴더를 돌려준다. (실제 내보내기와 같은 코드로 쓴다)"""
        UsbExporter._write_manifest(self.root / "manifest.csv", self.rows)
        return self.root


@pytest.fixture
def export(tmp_path):
    """빈 내보내기 폴더 도우미."""
    return Export(tmp_path / "export")


# ---------- manifest ----------

def test_manifest를_읽는다(export):
    export.add(1, "P1", "OK")
    export.add(2, "P2", "NG", "solder")
    entries = read_manifest(export.finish())
    assert [(e.face, e.human_result, e.defect_type) for e in entries] == [(1, "OK", ""), (2, "NG", "solder")]
    assert entries[0].image_path.is_file()


def test_manifest가_없거나_열이_빠지면_알린다(tmp_path):
    with pytest.raises(DatasetError, match="찾을 수 없습니다"):
        read_manifest(tmp_path)
    (tmp_path / "manifest.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    with pytest.raises(DatasetError, match="필요한 열"):
        read_manifest(tmp_path)


@pytest.mark.parametrize(
    "change,message",
    [({"face": "9"}, "면 번호"), ({"face": "x"}, "잘못"), ({"rel_path": "../밖.jpg"}, "잘못"), ({"human_result": "MAYBE"}, "판정")],
)
def test_manifest의_잘못된_줄은_줄_번호와_함께_거부한다(export, change, message):
    export.add(1, "P1", "OK")
    folder = export.finish()
    rows = list(csv.DictReader((folder / "manifest.csv").open(encoding="utf-8-sig")))
    rows[0].update(change)
    with (folder / "manifest.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    with pytest.raises(DatasetError, match=f"2번째 줄.*{message}|{message}"):
        read_manifest(folder)


# ---------- 품질 ----------

def test_정상_이미지는_문제가_없다(tmp_path):
    _write(tmp_path / "a.jpg", _good(1, 0))
    q = assess_image(tmp_path / "a.jpg")
    assert q.problems == () and (q.height, q.width) == SIZE and q.digest


def test_어둡고_밝고_흐린_이미지를_찾는다(tmp_path):
    _write(tmp_path / "dark.jpg", np.full((120, 160, 3), 5, np.uint8))
    _write(tmp_path / "bright.jpg", np.full((120, 160, 3), 250, np.uint8))
    _write(tmp_path / "blur.jpg", cv2.GaussianBlur(_good(1, 0), (0, 0), 12))
    assert PROBLEM_DARK in assess_image(tmp_path / "dark.jpg").problems
    assert PROBLEM_BRIGHT in assess_image(tmp_path / "bright.jpg").problems
    assert PROBLEM_BLURRY in assess_image(tmp_path / "blur.jpg").problems


def test_읽을_수_없는_파일과_없는_파일(tmp_path):
    (tmp_path / "bad.jpg").write_bytes(b"not an image")
    (tmp_path / "empty.jpg").write_bytes(b"")
    for name in ("bad.jpg", "empty.jpg", "none.jpg"):
        assert assess_image(tmp_path / name).problems == (PROBLEM_UNREADABLE,)


def test_기준값을_바꿀_수_있다(tmp_path):
    _write(tmp_path / "a.jpg", _good(1, 0))
    assert PROBLEM_BLURRY in assess_image(tmp_path / "a.jpg", QualityLimits(min_sharpness=1e9)).problems


# ---------- 만들기 ----------

def _count(folder: Path) -> int:
    """폴더 안 이미지 수."""
    return len(list(folder.rglob("*.jpg"))) if folder.exists() else 0


def test_정상은_학습과_시험으로_나뉘고_불량은_유형_폴더로_간다(export, tmp_path):
    for n in range(40):
        export.add(1, f"OK{n}", "OK", image=_good(1, n))
    export.add(1, "NG1", "NG", "solder")
    export.add(1, "NG2", "NG", "screw_missing")
    out = tmp_path / "out"
    report = build_dataset(export.finish(), out, BuildOptions(test_ratio=0.25))
    c = report.faces[1]
    assert c.train_normal + c.test_normal == 40 and c.test_normal > 0 and c.train_normal > c.test_normal
    assert c.abnormal == 2 and c.excluded == 0
    assert _count(out / "face1" / "normal") == c.train_normal
    assert _count(out / "face1" / "normal_test") == c.test_normal
    assert _count(out / "face1" / "abnormal" / "solder") == 1 and _count(out / "face1" / "abnormal" / "screw_missing") == 1
    assert (out / "dataset_report.csv").is_file()


def test_같은_입력은_같은_나눔이고_ID로_정해진다(export, tmp_path):
    for n in range(30):
        export.add(2, f"P{n}", "OK", image=_good(2, n))
    folder = export.finish()
    a = build_dataset(folder, tmp_path / "a")
    b = build_dataset(folder, tmp_path / "b")
    assert sorted(p.relative_to(tmp_path / "a").as_posix() for p in (tmp_path / "a").rglob("*.jpg")) == sorted(
        p.relative_to(tmp_path / "b").as_posix() for p in (tmp_path / "b").rglob("*.jpg")
    )
    assert a.faces[2].train_normal == b.faces[2].train_normal
    assert split_of("abc", 0.0) == "train" and split_of("abc", 0.999) == "test"


def test_미확정과_품질_문제_이미지는_제외하고_이유를_표에_남긴다(export, tmp_path):
    export.add(3, "GOOD", "OK")
    export.add(3, "NOCONFIRM", "")
    export.add(3, "DARK", "OK", image=np.full((120, 160, 3), 3, np.uint8))
    export.add(3, "BROKEN", "OK", image=_good(3, 9))
    (export.root / "images" / export.rows[-1].rel_path).write_bytes(b"broken")
    export.add(3, "ODDSIZE", "OK", image=make_sample_image(3, 1, size=(200, 150), seed=77))
    out = tmp_path / "out"
    report = build_dataset(export.finish(), out, BuildOptions(test_ratio=0))
    assert report.unconfirmed == 1 and report.faces[3].excluded == 3 and report.faces[3].train_normal == 1
    rows = list(csv.DictReader((out / "dataset_report.csv").open(encoding="utf-8-sig")))
    by_product = {r["product_id"]: r for r in rows}
    assert "NOCONFIRM" not in by_product  # 미확정은 표에 없고 경고로만 센다
    assert by_product["GOOD"]["상태"] == "포함" and by_product["GOOD"]["저장 위치"].startswith("face3/normal/")
    assert PROBLEM_DARK in by_product["DARK"]["문제"] and by_product["DARK"]["상태"] == "제외"
    assert PROBLEM_UNREADABLE in by_product["BROKEN"]["문제"]
    assert PROBLEM_SIZE in by_product["ODDSIZE"]["문제"]
    assert any("미확정" in w or "확정하지" in w for w in report.warnings)


def test_중복_파일은_첫_번째만_남긴다(export, tmp_path):
    image = _good(4, 0)
    export.add(4, "A", "OK", image=image)
    export.add(4, "B", "OK", image=image)  # 같은 내용
    report = build_dataset(export.finish(), tmp_path / "out", BuildOptions(test_ratio=0))
    assert report.faces[4].train_normal == 1 and report.faces[4].excluded == 1
    rows = list(csv.DictReader((tmp_path / "out" / "dataset_report.csv").open(encoding="utf-8-sig")))
    assert PROBLEM_DUPLICATE in next(r for r in rows if r["product_id"] == "B")["문제"]


def test_keep_flagged이면_품질_문제가_있어도_포함한다(export, tmp_path):
    export.add(5, "DARK", "OK", image=np.full((120, 160, 3), 3, np.uint8))
    report = build_dataset(export.finish(), tmp_path / "out", BuildOptions(test_ratio=0, keep_flagged=True))
    assert report.faces[5].train_normal == 1 and report.faces[5].excluded == 0


def test_경고는_부족한_면과_불량_없는_면을_알려준다(export, tmp_path):
    export.add(1, "P", "OK")
    report = build_dataset(export.finish(), tmp_path / "out", BuildOptions(test_ratio=0))
    text = "\n".join(report.warnings)
    assert f"권장 {MIN_TRAIN_RECOMMENDED}장" in text and "불량 이미지가 없어" in text
    assert "면 5: 이미지가 없습니다" in text


def test_출력_폴더가_비어_있지_않으면_거부한다(export, tmp_path):
    export.add(1, "P", "OK")
    folder = export.finish()
    out = tmp_path / "out"
    out.mkdir()
    (out / "이전결과.txt").write_text("x", encoding="utf-8")
    with pytest.raises(DatasetError, match="비어 있지 않습니다"):
        build_dataset(folder, out)
    assert (out / "이전결과.txt").exists()  # 기존 파일을 건드리지 않는다


def test_잘못된_시험_비율과_빈_manifest를_거부한다(export, tmp_path):
    export.add(1, "P", "OK")
    folder = export.finish()
    with pytest.raises(DatasetError, match="시험 비율"):
        build_dataset(folder, tmp_path / "o1", BuildOptions(test_ratio=1.0))
    empty = Export(tmp_path / "empty")
    with pytest.raises(DatasetError, match="이미지가 없습니다"):
        build_dataset(empty.finish(), tmp_path / "o2")


def test_원본_내보내기_폴더는_바뀌지_않는다(export, tmp_path):
    export.add(1, "P", "OK")
    folder = export.finish()
    before = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*"))
    build_dataset(folder, tmp_path / "out")
    assert sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*")) == before
