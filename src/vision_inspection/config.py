"""설정 파일(yaml)을 읽는다."""
from __future__ import annotations

from pathlib import Path

import yaml


def load_config(path: Path) -> dict:
    """yaml 설정 파일을 읽어 딕셔너리로 돌려준다."""
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def save_cameras(path: Path, cameras: dict) -> None:
    """설정 파일의 cameras 항목만 바꿔 저장한다. (나머지 항목은 그대로, 주석은 사라진다)"""
    cfg = load_config(path) if path.exists() else {}
    cfg["cameras"] = cameras
    path.write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
