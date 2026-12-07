"""설정 파일(yaml)을 읽는다."""
from __future__ import annotations

from pathlib import Path

import yaml


def load_config(path: Path) -> dict:
    """yaml 설정 파일을 읽어 딕셔너리로 돌려준다."""
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}
