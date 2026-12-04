"""logging_setup.py 테스트: 로그 폴더 생성, 파일 기록, 중복 핸들러 방지."""

from __future__ import annotations

import logging

import pytest

from vision_inspection.config import LoggingConfig
from vision_inspection.logging_setup import LOG_FILE_NAME, setup_logging


@pytest.fixture(autouse=True)
def restore_root_logger():
    """테스트가 끝나면 루트 로거를 원래대로 돌려놓는다."""
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    yield
    for h in list(root.handlers):
        if h not in handlers:
            root.removeHandler(h)
            h.close()
    root.setLevel(level)


def _flush() -> None:
    """파일 핸들러가 디스크에 쓰도록 비운다."""
    for h in logging.getLogger().handlers:
        h.flush()


def test_creates_dir_and_writes_file(tmp_path):
    """없는 폴더를 만들고, 한글 메시지를 로그 파일에 기록한다."""
    log_dir = tmp_path / "logs" / "nested"
    setup_logging(LoggingConfig(dir=log_dir, level="INFO"))
    logging.getLogger("test").info("카메라 연결 시도")
    _flush()
    assert "카메라 연결 시도" in (log_dir / LOG_FILE_NAME).read_text(encoding="utf-8")


def test_level_filters_messages(tmp_path):
    """설정한 수준보다 낮은 메시지는 기록되지 않는다."""
    setup_logging(LoggingConfig(dir=tmp_path, level="WARNING"))
    logging.getLogger("test").info("기록되면 안 됨")
    logging.getLogger("test").error("기록됨")
    _flush()
    text = (tmp_path / LOG_FILE_NAME).read_text(encoding="utf-8")
    assert "기록되면 안 됨" not in text
    assert "기록됨" in text


def test_repeated_setup_does_not_duplicate(tmp_path):
    """여러 번 호출해도 같은 메시지가 중복 기록되지 않는다."""
    cfg = LoggingConfig(dir=tmp_path, level="INFO")
    setup_logging(cfg)
    setup_logging(cfg)
    logging.getLogger("test").info("한 번만")
    _flush()
    assert (tmp_path / LOG_FILE_NAME).read_text(encoding="utf-8").count("한 번만") == 1
