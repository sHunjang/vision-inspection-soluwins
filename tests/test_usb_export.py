"""storage/usb_export.py 테스트: 임시 폴더를 USB 처럼 쓰고, DB 덤프는 임시 PostgreSQL 로 확인한다."""

from __future__ import annotations

import csv
import shutil
from datetime import date
from pathlib import Path

import pytest
from conftest import APP_PASSWORD, APP_USER
from fakes import NOW

from vision_inspection.config import DatabaseConfig
from vision_inspection.domain.usb import ExportRow, UsbError, UsbResult
from vision_inspection.storage import usb_export
from vision_inspection.storage.usb_export import BACKUP_DIR, EXPORT_DIR, UsbExporter

DAY = date(2026, 12, 4)


class FakeHistory:
    """DB 대신 정해 둔 행을 돌려주는 가짜."""

    def __init__(self, rows: list[ExportRow] | Exception) -> None:
        """rows 가 예외이면 조회가 그 오류로 실패한다."""
        self.rows = rows
        self.calls: list[tuple] = []

    def export_rows(self, date_from, date_to, confirmed_only=True):
        """조회 인자를 기록하고 행을 돌려준다."""
        self.calls.append((date_from, date_to, confirmed_only))
        if isinstance(self.rows, Exception):
            raise self.rows
        return self.rows


def _cfg(port: int = 1, user: str = "x", password: str = "x", name: str = "vision") -> DatabaseConfig:
    """접속 정보."""
    return DatabaseConfig(host="127.0.0.1", port=port, name=name, user=user, password=password, sslmode="disable")


@pytest.fixture
def world(tmp_path):
    """이미지 폴더, 대기열 폴더, USB 폴더를 만든다. (USB 폴더는 이미 연결된 상태)"""
    images, outbox, usb = tmp_path / "images", tmp_path / "outbox", tmp_path / "usb"
    for d in (images, outbox, usb):
        d.mkdir()
    return images, outbox, usb


def _make_image(root: Path, rel: str, size: int = 100) -> Path:
    """가짜 이미지 파일."""
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    return path


def _exporter(world, rows=None, cfg=None, usb="auto") -> UsbExporter:
    """테스트용 내보내기 담당."""
    images, outbox, usb_dir = world
    return UsbExporter(usb_dir if usb == "auto" else usb, images, outbox, cfg or _cfg(), FakeHistory(rows or []))


@pytest.fixture(autouse=True)
def no_pg_dump_by_default(monkeypatch):
    """기본은 pg_dump 가 없는 환경으로 둔다. (DB 덤프를 확인하는 테스트만 따로 켠다)"""
    monkeypatch.setattr(usb_export, "find_pg_dump", lambda: None)


def test_상태_글자(world, tmp_path):
    assert _exporter(world, usb=None).status_text() == "-"
    assert "없음" in _exporter(world, usb=tmp_path / "없는USB").status_text()
    assert "연결됨" in _exporter(world).status_text()


def test_백업은_이미지와_대기열을_복사한다(world):
    images, outbox, usb = world
    _make_image(images, "2026-12-04/P1/aaaa1111/f1.jpg")
    _make_image(images, "2026-12-04/P1/aaaa1111/f2.jpg")
    (outbox / "_failed").mkdir()
    (outbox / "000001.json").write_text("{}", encoding="utf-8")
    (outbox / "_failed" / "000002.json").write_text("{}", encoding="utf-8")
    result = _exporter(world).backup()
    assert result.copied == 4 and result.failed == 0 and result.ok
    assert (usb / BACKUP_DIR / "images" / "2026-12-04" / "P1" / "aaaa1111" / "f1.jpg").read_bytes() == b"x" * 100
    assert (usb / BACKUP_DIR / "outbox" / "_failed" / "000002.json").exists()
    assert any("pg_dump" in w for w in result.warnings)  # DB 덤프는 건너뛰었다고 알린다


def test_다시_백업하면_복사하지_않고_건너뛴다(world):
    images, _, _ = world
    _make_image(images, "d/p/i/f1.jpg")
    exporter = _exporter(world)
    exporter.backup()
    again = exporter.backup()
    assert again.copied == 0 and again.skipped == 1


def test_크기가_달라진_파일은_다시_복사한다(world):
    images, _, usb = world
    src = _make_image(images, "d/p/i/f1.jpg", 100)
    exporter = _exporter(world)
    exporter.backup()
    src.write_bytes(b"y" * 150)
    again = exporter.backup()
    assert again.copied == 1
    assert (usb / BACKUP_DIR / "images" / "d/p/i/f1.jpg").stat().st_size == 150


def test_임시_파일은_백업하지_않는다(world):
    images, _, usb = world
    _make_image(images, "d/p/i/f1.jpg.tmp")
    result = _exporter(world).backup()
    assert result.copied == 0
    assert not list(usb.rglob("*.tmp"))


def test_USB가_없거나_설정이_없으면_시작하지_않는다(world, tmp_path):
    with pytest.raises(UsbError, match="설정"):
        _exporter(world, usb=None).backup()
    with pytest.raises(UsbError, match="찾을 수 없습니다"):
        _exporter(world, usb=tmp_path / "없음").backup()


def test_용량이_부족하면_복사_전에_멈춘다(world, monkeypatch):
    images, _, _ = world
    _make_image(images, "d/p/i/f1.jpg")
    monkeypatch.setattr(shutil, "disk_usage", lambda _p: shutil._ntuple_diskusage(10, 9, 1))
    with pytest.raises(UsbError, match="공간이 부족"):
        _exporter(world).backup()


def test_복사_크기가_다르면_실패로_세고_가짜_파일을_남기지_않는다(world, monkeypatch):
    images, _, usb = world
    _make_image(images, "d/p/i/f1.jpg", 100)

    def truncated(src, dst, **_kw):
        """절반만 쓰는 고장난 복사."""
        Path(dst).write_bytes(Path(src).read_bytes()[:50])

    monkeypatch.setattr(usb_export.shutil, "copyfile", truncated)
    result = _exporter(world).backup()
    assert result.failed == 1 and not result.ok
    assert not (usb / BACKUP_DIR / "images" / "d/p/i/f1.jpg").exists()
    assert not list(usb.rglob("*.part"))


def test_연속으로_실패하면_USB가_빠진_것으로_보고_멈춘다(world):
    images, _, usb = world
    for n in range(8):
        _make_image(images, f"d/p/i/f{n}.jpg")
    (usb / BACKUP_DIR).mkdir()
    (usb / BACKUP_DIR / "images").write_text("파일이 폴더 자리에 있음", encoding="utf-8")  # 폴더를 만들 수 없게 방해
    result = _exporter(world).backup()
    assert result.failed == usb_export.MAX_CONSECUTIVE_FAILURES
    assert any("연속" in w for w in result.warnings)


def test_취소하면_중간에_멈춘다(world):
    images, _, _ = world
    for n in range(40):
        _make_image(images, f"d/p/i/f{n}.jpg")
    exporter = _exporter(world)
    result = exporter.backup(progress=lambda _t: exporter.cancel())
    assert result.cancelled and not result.ok
    assert 0 < result.copied < 40
    assert "중단" in result.summary()


def test_한_번에_하나만_실행된다(world):
    exporter = _exporter(world)
    assert exporter._busy.acquire(blocking=False)
    with pytest.raises(UsbError, match="실행 중"):
        exporter.backup()
    exporter._busy.release()


def test_DB_덤프를_만든다(world, pg, monkeypatch):
    pg_dump = shutil.which("pg_dump") or next(iter(Path(r"C:\Program Files\PostgreSQL").glob("*/bin/pg_dump.exe")), None)
    if pg_dump is None:
        pytest.skip("pg_dump 가 없어 건너뜁니다")
    monkeypatch.setattr(usb_export, "find_pg_dump", lambda: str(pg_dump))
    exporter = _exporter(world, cfg=_cfg(pg["port"], APP_USER, APP_PASSWORD))
    result = exporter.backup()
    dumps = list((world[2] / BACKUP_DIR / "db").glob("*.dump"))
    assert result.ok, result.warnings
    assert len(dumps) == 1 and dumps[0].stat().st_size > 0


def test_DB_덤프가_실패해도_이미지_백업은_유지되고_경고만_남는다(world, pg, monkeypatch):
    pg_dump = shutil.which("pg_dump") or next(iter(Path(r"C:\Program Files\PostgreSQL").glob("*/bin/pg_dump.exe")), None)
    if pg_dump is None:
        pytest.skip("pg_dump 가 없어 건너뜁니다")
    monkeypatch.setattr(usb_export, "find_pg_dump", lambda: str(pg_dump))
    _make_image(world[0], "d/p/i/f1.jpg")
    result = _exporter(world, cfg=_cfg(pg["port"], APP_USER, "비밀-값-123", name="없는_데이터베이스")).backup()
    assert result.copied == 1
    assert any("DB 백업에 실패" in w for w in result.warnings)
    assert not list((world[2] / BACKUP_DIR).rglob("*.dump*"))
    assert "비밀-값-123" not in " ".join(result.warnings)


def _rows(images: Path) -> list[ExportRow]:
    """파일이 실제로 있는 내보내기 행 2개."""
    out = []
    for face, (human, defect) in enumerate((("OK", ""), ("NG", "solder")), start=1):
        rel = f"2026-12-04/P1/aaaa1111/f{face}.jpg"
        _make_image(images, rel)
        out.append(ExportRow("id-1", "P1", NOW, face, rel, human, defect, "", "메모, 쉼표 포함"))
    return out


def test_내보내기는_이미지와_manifest를_만든다(world):
    images, _, usb = world
    exporter = _exporter(world, _rows(images))
    result = exporter.export(DAY, DAY)
    folder = usb / EXPORT_DIR / "2026-12-04_2026-12-04"
    assert result.copied == 2 and result.ok
    assert (folder / "images" / "2026-12-04/P1/aaaa1111/f2.jpg").exists()
    raw = (folder / "manifest.csv").read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")  # 엑셀용 BOM
    rows = list(csv.reader(raw.decode("utf-8-sig").splitlines()))
    assert rows[0][0] == "inspection_id" and len(rows) == 3
    assert rows[2][5:7] == ["NG", "solder"] and rows[2][8] == "메모, 쉼표 포함"


def test_다시_내보내면_건너뛴다(world):
    exporter = _exporter(world, _rows(world[0]))
    exporter.export(DAY, DAY)
    assert exporter.export(DAY, DAY).skipped == 2


def test_원본_이미지가_없으면_실패로_세고_나머지는_계속한다(world):
    images, _, _ = world
    rows = _rows(images)
    (images / rows[0].rel_path).unlink()
    result = _exporter(world, rows).export(DAY, DAY)
    assert result.failed == 1 and result.copied == 1 and not result.ok
    assert result.summary().startswith("내보내기 일부 실패")


def test_내보낼_검사가_없으면_이유를_알린다(world):
    with pytest.raises(UsbError, match="내보낼 검사가 없습니다"):
        _exporter(world, []).export(DAY, DAY)


def test_기간이_거꾸로면_거부한다(world):
    with pytest.raises(UsbError, match="늦습니다"):
        _exporter(world).export(date(2026, 12, 5), DAY)


def test_DB_조회_실패는_UsbError로_바뀐다(world):
    with pytest.raises(UsbError, match="연결"):
        _exporter(world, RuntimeError("DB 연결 안 됨")).export(DAY, DAY)


def test_요약_글자():
    ok = UsbResult("백업", copied=3, skipped=1, total_bytes=5 * 1024 * 1024)
    assert ok.summary() == "백업 완료: 복사 3장, 건너뜀 1장, 5 MB"
    assert "실패 2장" in UsbResult("백업", failed=2).summary()
