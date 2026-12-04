"""실행 파일(PyInstaller)로 묶였을 때의 경로 계산 테스트."""

from __future__ import annotations

import sys
from pathlib import Path

from vision_inspection import app


def test_소스로_실행하면_저장소_폴더가_기준이다():
    root = app.app_root()
    assert (root / "src" / "vision_inspection").is_dir()


def test_실행_파일로_묶이면_실행_파일_폴더가_기준이다(monkeypatch, tmp_path):
    exe = tmp_path / "vision-inspection.exe"
    exe.write_bytes(b"")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    assert app.app_root() == Path(tmp_path).resolve()
