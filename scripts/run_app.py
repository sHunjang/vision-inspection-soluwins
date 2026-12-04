"""PyInstaller 가 묶을 시작 파일. 소스로도 실행할 수 있다. (python scripts\run_app.py)"""

from __future__ import annotations

import sys
from pathlib import Path

if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from vision_inspection.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main())
