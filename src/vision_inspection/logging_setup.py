"""로그 설정: 날짜별 파일 회전 저장과 콘솔 출력.

카메라, 저장, DB 오류는 반드시 logging 으로 남긴다는 프로젝트 규칙을 지키기 위한 기반이다.
"""

from __future__ import annotations

import logging
from logging.handlers import TimedRotatingFileHandler

from vision_inspection.config import LoggingConfig

LOG_FILE_NAME = "vision-inspection.log"
LOG_FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"
BACKUP_DAYS = 30  # 이보다 오래된 로그 파일은 자동으로 지운다
_HANDLER_TAG = "_vision_inspection_handler"  # 우리가 붙인 핸들러를 구분하는 표시


def setup_logging(cfg: LoggingConfig) -> None:
    """루트 로거에 파일(하루 단위 회전)과 콘솔 핸들러를 붙인다. 여러 번 불러도 중복되지 않는다."""
    root = logging.getLogger()
    root.setLevel(cfg.level)

    for handler in list(root.handlers):  # 이전 호출에서 붙인 핸들러 제거
        if getattr(handler, _HANDLER_TAG, False):
            root.removeHandler(handler)
            handler.close()

    cfg.dir.mkdir(parents=True, exist_ok=True)
    formatter = logging.Formatter(LOG_FORMAT)

    file_handler = TimedRotatingFileHandler(
        cfg.dir / LOG_FILE_NAME, when="midnight", backupCount=BACKUP_DAYS, encoding="utf-8"
    )
    console_handler = logging.StreamHandler()

    for handler in (file_handler, console_handler):
        handler.setFormatter(formatter)
        setattr(handler, _HANDLER_TAG, True)
        root.addHandler(handler)
