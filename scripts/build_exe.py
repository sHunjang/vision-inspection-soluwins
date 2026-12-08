"""검사 프로그램을 exe(폴더형)로 묶는다.  결과: dist/vision-inspection/

실행 (PyTorch 없는 깨끗한 환경에서 할 것. 환경 안에 학습 도구가 있으면 exe 가 아주 커진다):
    pip install pyinstaller
    python scripts/build_exe.py
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist" / "vision-inspection"
NAME = "vision-inspection"


def fix_openssl() -> None:
    """psycopg 가 가져온 OpenSSL DLL 이 Python 의 것을 덮어써서 _ssl 오류가 나는 문제를 막는다.

    exe 폴더의 libcrypto/libssl 을 현재 Python 의 것으로 되돌린다.
    """
    internal = DIST / "_internal"
    base = Path(sys.base_prefix)
    for pattern in ("libcrypto-3*.dll", "libssl-3*.dll"):
        # conda Python 은 Library/bin, 일반 Python 은 DLLs 또는 설치 폴더에 OpenSSL 이 있다.
        folders = [base, base / "DLLs", base / "Library" / "bin"]
        for src in [f for d in folders for f in d.glob(pattern)]:
            for dst in internal.glob(pattern):
                shutil.copy2(src, dst)
                print(f"OpenSSL DLL 교체: {dst.name}")


def main() -> None:
    """PyInstaller 로 묶고, 설정 견본을 함께 넣는다."""
    cmd = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
        "--name", NAME, "--windowed", "--onedir",
        "--paths", str(ROOT / "src"),
        "--collect-submodules", "vision_inspection",
        "--collect-all", "harvesters", "--collect-all", "genicam",  # 산업용 카메라(함수 안에서 불러와 자동 감지 안 됨)
        "--distpath", str(ROOT / "dist"),
        "--workpath", str(ROOT / "build"),
        "--specpath", str(ROOT / "build"),
        str(ROOT / "scripts" / "run_app.py"),
    ]
    subprocess.run(cmd, check=True)
    fix_openssl()
    (DIST / "configs").mkdir(exist_ok=True)
    shutil.copy2(ROOT / "configs" / "config.example.yaml", DIST / "configs" / "config.example.yaml")
    print(f"완료: {DIST}")


if __name__ == "__main__":
    main()
