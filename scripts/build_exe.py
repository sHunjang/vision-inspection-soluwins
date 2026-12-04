r"""PyInstaller 로 실행 파일 폴더(dist\vision-inspection)를 만든다.

사용법 (PowerShell, vision-dev 활성화 후):
    python scripts\build_exe.py

결과: dist\vision-inspection\vision-inspection.exe (onedir 방식: 폴더째 복사해서 쓴다)
설정 파일은 dist\vision-inspection\configs\config.local.yaml 에 직접 만든다. (예시 파일이 함께 복사된다)
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "vision-inspection"
# 서버 PC 배포에 필요 없는 큰 라이브러리는 뺀다 (PyTorch 가 설치되어 있어도 묶이지 않게)
EXCLUDES = ["torch", "torchvision", "anomalib", "tkinter", "matplotlib", "pytest", "IPython", "scipy", "pandas"]


def fix_openssl(out: Path) -> None:
    """묶인 OpenSSL DLL 을 파이썬 본체(conda) 것으로 바꾼다.

    psycopg 가 가진 같은 이름의 다른 버전 DLL 이 덮어쓰면, 파이썬의 _ssl 이 'DLL load failed' 로 실행되지 않는다.
    """
    source = Path(sys.base_prefix) / "Library" / "bin"
    for name in ("libcrypto-3-x64.dll", "libssl-3-x64.dll"):
        if (source / name).exists():
            shutil.copy2(source / name, out / "_internal" / name)
            print(f"OpenSSL DLL 교체: {name}")


def main() -> int:
    """빌드를 실행하고 OpenSSL DLL 을 바로잡고 예시 설정 파일을 복사한다."""
    import PyInstaller.__main__ as pyi

    args = [
        str(ROOT / "scripts" / "run_app.py"),
        "--name", NAME,
        "--noconfirm", "--clean",
        "--windowed",
        "--paths", str(ROOT / "src"),
        "--distpath", str(ROOT / "dist"),
        "--workpath", str(ROOT / "build"),
        "--specpath", str(ROOT / "build"),
    ]
    for module in EXCLUDES:
        args += ["--exclude-module", module]
    pyi.run(args)

    out = ROOT / "dist" / NAME
    fix_openssl(out)
    configs = out / "configs"
    configs.mkdir(exist_ok=True)
    shutil.copy2(ROOT / "configs" / "config.example.yaml", configs / "config.example.yaml")
    print(f"완료: {out / (NAME + '.exe')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
