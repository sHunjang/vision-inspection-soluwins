r"""빌드된 dist\vision-inspection 폴더를 버전이 붙은 배포용 zip 으로 묶는다.

사용법 (PowerShell, 먼저 python scripts\build_exe.py 를 실행해 둘 것):
    python scripts\package_release.py

결과: dist\vision-inspection-<버전>.zip
  vision-inspection-<버전>\app\...        실행 파일 폴더
  vision-inspection-<버전>\install.ps1    설치, 자동 실행 등록, 되돌리기 스크립트
  vision-inspection-<버전>\VERSION        버전 번호
"""

from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from vision_inspection import __version__


def package(dist: Path = ROOT / "dist", version: str = __version__) -> Path:
    """dist 의 빌드 결과를 zip 으로 묶고 경로를 돌려준다. 빌드 결과가 없으면 FileNotFoundError."""
    built = dist / "vision-inspection"
    if not (built / "vision-inspection.exe").exists():
        raise FileNotFoundError(f"빌드 결과가 없습니다. 먼저 python scripts/build_exe.py 를 실행하세요: {built}")
    name = f"vision-inspection-{version}"
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / name
        shutil.copytree(built, stage / "app")
        shutil.copy2(ROOT / "scripts" / "install.ps1", stage / "install.ps1")
        (stage / "VERSION").write_text(version + "\n", encoding="utf-8")
        archive = shutil.make_archive(str(dist / name), "zip", root_dir=tmp, base_dir=name)
    return Path(archive)


def main() -> int:
    """배포 zip 을 만든다."""
    try:
        archive = package()
    except FileNotFoundError as exc:
        print(exc)
        return 1
    print(f"완료: {archive} ({archive.stat().st_size / 1024 / 1024:.0f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
