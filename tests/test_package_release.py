"""scripts/package_release.py 테스트. 가짜 빌드 결과로 zip 구조를 확인한다."""

from __future__ import annotations

import importlib.util
import zipfile
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "package_release.py"


def _load():
    spec = importlib.util.spec_from_file_location("package_release", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_빌드_결과가_없으면_안내와_함께_실패한다(tmp_path):
    with pytest.raises(FileNotFoundError, match="build_exe"):
        _load().package(dist=tmp_path, version="9.9.9")


def test_배포_zip에_앱_설치_스크립트_버전이_들어간다(tmp_path):
    built = tmp_path / "vision-inspection"
    (built / "_internal").mkdir(parents=True)
    (built / "vision-inspection.exe").write_bytes(b"x")
    archive = _load().package(dist=tmp_path, version="9.9.9")
    assert archive.name == "vision-inspection-9.9.9.zip"
    with zipfile.ZipFile(archive) as z:
        names = set(z.namelist())
        assert "vision-inspection-9.9.9/app/vision-inspection.exe" in names
        assert "vision-inspection-9.9.9/install.ps1" in names
        assert z.read("vision-inspection-9.9.9/VERSION").decode().strip() == "9.9.9"
