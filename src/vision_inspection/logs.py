"""로그를 화면과 파일에 함께 남긴다. (현장에서 문제가 생겼을 때 원인을 찾기 위해)"""
from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path


def setup_logging(log_dir: Path | None = None) -> Path | None:
    """콘솔에 로그를 찍고, log_dir 이 있으면 파일(vision.log)에도 남긴다.

    파일은 1MB 가 되면 새로 시작하고 5개까지만 보관해서 디스크가 차지 않는다.
    같은 함수를 여러 번 불러도 로그가 중복으로 찍히지 않는다.
    """
    root = logging.getLogger()
    for h in list(root.handlers):
        root.removeHandler(h)
    root.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    console = logging.StreamHandler()
    console.setFormatter(fmt)
    root.addHandler(console)
    if log_dir is None:
        return None
    log_dir.mkdir(parents=True, exist_ok=True)
    path = log_dir / "vision.log"
    fh = RotatingFileHandler(path, maxBytes=1_000_000, backupCount=5, encoding="utf-8")
    fh.setFormatter(fmt)
    root.addHandler(fh)
    return path
