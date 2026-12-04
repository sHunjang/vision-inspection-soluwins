"""프로그램 조립: 설정을 읽고 부품(카메라, 저장, DB, 검사 흐름, 화면)을 만들어 연결한다.

이 파일이 camera, storage, core, ui 를 모두 아는 유일한 곳이다. 각 부품은 서로를 직접 모르고, 여기서 연결된다.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Callable
from pathlib import Path

import cv2
import numpy as np
from PySide6.QtWidgets import QApplication, QMessageBox

from vision_inspection.camera.factory import build_sources
from vision_inspection.camera.manager import CameraManager
from vision_inspection.config import AppConfig, ConfigError, load_config
from vision_inspection.core.inspection_service import InspectionService
from vision_inspection.domain.defects import DEFAULT_DEFECT_TYPES
from vision_inspection.logging_setup import setup_logging
from vision_inspection.storage.image_store import ImageStore, ImageStoreError
from vision_inspection.storage.outbox import Outbox
from vision_inspection.storage.repository import PostgresRepository
from vision_inspection.storage.sender import OutboxSender
from vision_inspection.ui import ports
from vision_inspection.ui.bridge import ServiceBridge
from vision_inspection.ui.inspection_view import InspectionView
from vision_inspection.ui.main_window import MainWindow
from vision_inspection.ui.theme import build_stylesheet

logger = logging.getLogger(__name__)

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[2] / "configs" / "config.local.yaml"


def _show_fatal(message: str) -> None:
    """시작할 수 없을 때 작업자에게 이유를 보여준다. (콘솔이 없는 환경에서도 보이도록 창으로)"""
    logger.error(message)
    QMessageBox.critical(None, "시작할 수 없습니다", message)


def build_window(config: AppConfig) -> tuple[MainWindow, Callable[[], None]]:
    """설정으로 모든 부품을 만들어 연결하고, (창, 종료 정리 함수)를 돌려준다."""
    sources = build_sources(config.camera)
    manager = CameraManager(sources, config.camera.max_frame_age_ms)
    store = ImageStore(config.storage.image_root)
    outbox = Outbox(config.storage.outbox_dir)
    repository = PostgresRepository(config.database)
    sender = OutboxSender(outbox, repository, config.retry)

    bridge = ServiceBridge()
    service = InspectionService(
        manager, store, outbox, config.inspection, config.alert,
        on_event=bridge.emit_event, on_record_queued=sender.notify,
    )

    def camera_views() -> dict[int, ports.CameraView]:
        """면별 연결 상태와 최신 영상을 화면에 넘긴다."""
        views = {}
        for source in sources:
            frame = source.latest_frame()
            views[source.face] = ports.CameraView(state=source.state.value, image=frame.image if frame else None)
        return views

    def load_image(rel_path: str) -> np.ndarray | None:
        """저장된 이미지를 읽는다. 읽을 수 없으면 None. (한글 경로에서도 되도록 바이트로 읽어서 해석)"""
        try:
            data = np.fromfile(store.absolute_path(rel_path), dtype=np.uint8)
            return cv2.imdecode(data, cv2.IMREAD_COLOR)
        except (ImageStoreError, OSError):
            logger.warning("저장된 이미지를 읽지 못했습니다: %s", rel_path)
            return None

    def status_info() -> ports.StatusInfo:
        """상태 표시줄에 보여줄 정보."""
        status = sender.status
        return ports.StatusInfo(
            db_connected=status.connected,
            pending=status.pending,
            failed=status.failed,
            disk_free_gb=store.free_gb(),
            disk_label=store.root.drive or str(store.root.anchor),
            usb_text="-",  # USB 내보내기는 3-7에서 연결한다
        )

    view = InspectionView(service, bridge, DEFAULT_DEFECT_TYPES, camera_views, load_image)

    def shutdown() -> None:
        """종료할 때 스레드와 연결을 정리한다. 대기열에 남은 기록은 다음 실행 때 이어서 보낸다."""
        logger.info("프로그램을 종료합니다")
        sender.stop()
        manager.stop_all()
        repository.close()

    manager.start_all()
    sender.start()
    window = MainWindow(
        view, status_info, camera_views,
        outbox_warn_count=config.alert.outbox_warn_count,
        disk_warn_gb=config.alert.disk_free_warn_gb,
        on_close=shutdown,
    )
    return window, shutdown


def run(config_path: Path = DEFAULT_CONFIG_PATH) -> int:
    """프로그램을 실행한다. 종료 코드를 돌려준다. (0: 정상, 2: 설정 오류, 3: 시작 실패)"""
    app = QApplication(sys.argv)
    app.setStyleSheet(build_stylesheet())

    try:
        config = load_config(config_path)
    except ConfigError as exc:
        logging.basicConfig(level=logging.INFO)
        _show_fatal(str(exc))
        return 2
    setup_logging(config.logging)

    try:
        window, _shutdown = build_window(config)
    except (NotImplementedError, ImageStoreError, OSError) as exc:
        _show_fatal(f"프로그램을 시작하지 못했습니다.\n{exc}")
        return 3

    window.show()
    return app.exec()
