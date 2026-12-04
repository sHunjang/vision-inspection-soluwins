"""검사 흐름(core)과 화면 사이의 연결부.

core 는 PySide6 를 모르고 일반 함수로 알린다. 그 함수는 다른 스레드에서 불릴 수 있는데, 화면은 메인 스레드에서만
건드려야 한다. 여기서 Qt 신호로 바꾸면 Qt 가 알아서 메인 스레드로 전달해 준다. (스레드 문제를 이 한 곳에서 해결)
오래 걸리는 동작(촬영)은 별도 스레드에서 실행해 화면이 멈추지 않게 한다.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from vision_inspection.core.inspection_service import InspectionError, ServiceEvent

logger = logging.getLogger(__name__)


class _Task(QRunnable):
    """함수 하나를 다른 스레드에서 실행하고, 실패하면 오류 신호를 보낸다."""

    def __init__(self, func: Callable[[], object], failed: Callable[[str], None]) -> None:
        """func 는 실행할 함수, failed 는 실패 메시지를 알릴 함수."""
        super().__init__()
        self._func = func
        self._failed = failed

    def run(self) -> None:
        """함수를 실행한다. 검사 흐름 오류와 입력 오류는 메시지만, 그 밖의 오류는 로그를 남기고 알린다."""
        try:
            self._func()
        except (InspectionError, ValueError) as exc:
            self._failed(str(exc))
        except Exception as exc:
            logger.exception("백그라운드 동작 중 예상하지 못한 오류")
            self._failed(f"예상하지 못한 오류가 발생했습니다: {exc}")


class ServiceBridge(QObject):
    """core 의 알림을 Qt 신호로 바꾸고, 오래 걸리는 동작을 백그라운드로 실행한다."""

    event = Signal(object)  # ServiceEvent
    failed = Signal(str)  # 사용자에게 보여줄 오류 메시지

    def emit_event(self, event: ServiceEvent) -> None:
        """core 의 on_event 에 연결하는 함수. 어느 스레드에서 불려도 안전하다."""
        self.event.emit(event)

    def run_async(self, func: Callable[[], object]) -> None:
        """func 를 별도 스레드에서 실행한다. 실패하면 failed 신호가 간다."""
        QThreadPool.globalInstance().start(_Task(func, self.failed.emit))
