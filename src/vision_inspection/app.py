"""프로그램 조립: 설정을 읽고 부품(카메라, 저장, DB, 검사 흐름, 화면)을 만들어 연결한다.

이 파일이 camera, storage, core, ui 를 모두 아는 유일한 곳이다. 각 부품은 서로를 직접 모르고, 여기서 연결된다.
"""

from __future__ import annotations

import logging
import sys
import time
from collections.abc import Callable
from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from vision_inspection import __version__
from vision_inspection.camera.factory import build_sources
from vision_inspection.camera.manager import CameraManager
from vision_inspection.config import AiConfig, AppConfig, ConfigError, load_config
from vision_inspection.core.inspection_service import InspectionService, ServiceState
from vision_inspection.domain.defects import DEFAULT_DEFECT_TYPES
from vision_inspection.domain.history import HistoryError
from vision_inspection.domain.models import NUM_FACES
from vision_inspection.inference.base import Inferencer, ModelError
from vision_inspection.inference.loader import load_inferencer
from vision_inspection.logging_setup import recent_problems, setup_logging
from vision_inspection.storage.history_repository import PostgresHistory
from vision_inspection.storage.image_store import ImageStore, ImageStoreError
from vision_inspection.storage.outbox import Outbox
from vision_inspection.storage.repository import PostgresRepository
from vision_inspection.storage.sender import OutboxSender
from vision_inspection.storage.usb_export import UsbExporter
from vision_inspection.ui import ports
from vision_inspection.ui.bridge import ServiceBridge
from vision_inspection.ui.history_view import HistoryView
from vision_inspection.ui.inspection_view import InspectionView
from vision_inspection.ui.main_window import MainWindow
from vision_inspection.ui.status_view import StatusView
from vision_inspection.ui.theme import build_stylesheet

logger = logging.getLogger(__name__)


def app_root() -> Path:
    """프로그램 기준 폴더. 소스로 실행하면 저장소 폴더, 빌드한 실행 파일(PyInstaller)이면 실행 파일이 있는 폴더.
    (설정 파일 configs/config.local.yaml 을 이 폴더 기준으로 찾는다)"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


DEFAULT_CONFIG_PATH = app_root() / "configs" / "config.local.yaml"


def _show_fatal(message: str) -> None:
    """시작할 수 없을 때 작업자에게 이유를 보여준다. (콘솔이 없는 환경에서도 보이도록 창으로)"""
    logger.error(message)
    QMessageBox.critical(None, "시작할 수 없습니다", message)


def _load_defect_types(history: PostgresHistory) -> tuple[tuple[str, str], ...]:
    """DB 의 불량 유형을 읽는다. 연결할 수 없거나 비어 있으면 기본 목록을 쓴다. (검사는 DB 없이도 시작되어야 한다)"""
    try:
        types = history.defect_types()
    except HistoryError as exc:
        logger.warning("불량 유형을 DB에서 읽지 못해 기본 목록을 씁니다: %s", exc)
        return DEFAULT_DEFECT_TYPES
    return types or DEFAULT_DEFECT_TYPES


def _load_inferencer(ai: AiConfig) -> tuple[Inferencer | None, str]:
    """AI 모델을 읽는다. (추론기, 상태 글자). 설정이 없으면 사용 안 함, 모델이 잘못되었으면 AI 없이 계속하고 오류를 알린다.
    (모델 문제로 데이터 수집이 멈추면 안 되지만, 조용히 AI 가 꺼지면 모르고 지나가므로 화면에 알린다)"""
    if ai.model_dir is None:
        return None, "사용 안 함"
    try:
        inferencer = load_inferencer(ai.model_dir, ai.threads)
    except ModelError as exc:
        logger.error("AI 모델을 사용할 수 없습니다: %s", exc)
        return None, f"오류: {exc}"
    faces = ", ".join(str(f) for f in getattr(inferencer, "faces", ()))
    return inferencer, f"{inferencer.model_version} (면 {faces})"


def build_window(config: AppConfig) -> tuple[MainWindow, Callable[[], None]]:
    """설정으로 모든 부품을 만들어 연결하고, (창, 종료 정리 함수)를 돌려준다."""
    sources = build_sources(config.camera)
    manager = CameraManager(sources, config.camera.max_frame_age_ms)
    store = ImageStore(config.storage.image_root)
    outbox = Outbox(config.storage.outbox_dir)
    repository = PostgresRepository(config.database)
    sender = OutboxSender(outbox, repository, config.retry)

    inferencer, ai_text = _load_inferencer(config.ai)
    bridge = ServiceBridge()
    service = InspectionService(
        manager, store, outbox, config.inspection, config.alert,
        on_event=bridge.emit_event, on_record_queued=sender.notify, inferencer=inferencer,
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
            usb_text=usb.status_text(),
        )

    history = PostgresHistory(config.database)
    usb = UsbExporter(config.usb.path, store.root, outbox.directory, config.database, history)

    def detailed_status() -> ports.DetailedStatus:
        """상태 화면에 보여줄 자세한 정보."""
        sender_status = sender.status
        now = time.monotonic()
        cameras = []
        for source in sources:
            frame = source.latest_frame()
            cameras.append(ports.CameraDetail(source.face, source.state.value, frame.age_seconds(now) if frame else None, getattr(source, "reconnect_count", None)))
        return ports.DetailedStatus(
            cameras=tuple(cameras),
            db_connected=sender_status.connected,
            db_last_success_at=sender_status.last_success_at,
            db_last_error=sender_status.last_error,
            pending=sender_status.pending,
            failed=sender_status.failed,
            image_root=str(store.root),
            disk_free_gb=store.free_gb(),
            disk_label=store.root.drive or str(store.root.anchor),
            usb_text=usb.status_text(),
            recent_problems=tuple(recent_problems(config.logging.dir)),
            ai_text=ai_text,
        )

    def edit_blocker() -> str | None:
        """이력에서 판정을 고치면 안 되는 상황이면 그 이유를 돌려준다."""
        if service.state is not ServiceState.IDLE:
            return "검사 중에는 판정을 수정할 수 없습니다. 검사 화면에서 먼저 끝내세요"
        pending = sender.status.pending
        if pending > 0:
            return f"아직 DB로 보내지 못한 기록이 {pending}건 있습니다. 모두 전송된 뒤에 수정하세요"
        return None

    defect_types = _load_defect_types(history)
    view = InspectionView(service, bridge, defect_types, camera_views, load_image)
    history_view = HistoryView(history, defect_types, load_image, edit_blocker)
    status_view = StatusView(detailed_status, config.alert.outbox_warn_count, config.alert.disk_free_warn_gb, usb)

    def shutdown() -> None:
        """종료할 때 스레드와 연결을 정리한다. 대기열에 남은 기록은 다음 실행 때 이어서 보낸다."""
        logger.info("프로그램을 종료합니다")
        usb.cancel()
        sender.stop()
        manager.stop_all()
        repository.close()
        history.close()

    if ai_text.startswith("오류"):
        view.show_notice(f"AI 판정을 쓸 수 없습니다. 사람 판정만 진행합니다. {ai_text}", "error")
    manager.start_all()
    sender.start()
    window = MainWindow(
        view, history_view, status_view, status_info, camera_views,
        outbox_warn_count=config.alert.outbox_warn_count,
        disk_warn_gb=config.alert.disk_free_warn_gb,
        on_close=shutdown,
        banner=_sample_banner(config.camera.sample_faces),
    )
    return window, shutdown


def _sample_banner(sample_faces: tuple[int, ...]) -> str | None:
    """샘플 영상을 쓰는 면이 있으면 화면에 띄울 경고 문구를 만든다. 없으면 None."""
    if not sample_faces:
        return None
    which = "모든 면" if len(sample_faces) == NUM_FACES else "면 " + ", ".join(str(f) for f in sample_faces)
    return f"샘플 영상 사용 중 ({which}) - 실제 카메라가 아닙니다. 수집한 사진은 학습에 쓰지 마세요"


def check_runtime() -> bool:
    """실행에 필요한 외부 라이브러리가 모두 동작하는지 확인하고 결과를 로그에 남긴다.
    빌드한 실행 파일에 필요한 부품(OpenCV, ONNX Runtime, PostgreSQL 연결 라이브러리)이 빠지지 않았는지 보는 용도다."""
    ok = True
    try:
        import onnxruntime
        import psycopg

        logger.info("점검: OpenCV %s, ONNX Runtime %s, psycopg %s (libpq %s)", cv2.__version__, onnxruntime.__version__, psycopg.__version__, psycopg.pq.version())
    except Exception:
        logger.exception("점검 실패: 필요한 라이브러리를 사용할 수 없습니다")
        ok = False
    return ok


def run(config_path: Path = DEFAULT_CONFIG_PATH, selftest_ms: int | None = None) -> int:
    """프로그램을 실행한다. 종료 코드를 돌려준다. (0: 정상, 2: 설정 오류, 3: 시작 실패, 4: 점검 실패)
    selftest_ms 가 있으면 라이브러리를 점검하고 창을 띄운 뒤 그 시간(밀리초)이 지나면 스스로 종료한다. (빌드 확인용)"""
    app = QApplication(sys.argv)
    app.setStyleSheet(build_stylesheet())

    try:
        config = load_config(config_path)
    except ConfigError as exc:
        logging.basicConfig(level=logging.INFO)
        _show_fatal(str(exc))
        return 2
    setup_logging(config.logging)
    logger.info("PCB 외관 검사 v%s 를 시작합니다 (카메라 모드: %s)", __version__, config.camera.mode)
    if config.camera.sample_faces:
        logger.warning("샘플 영상을 쓰는 면이 있습니다 (면 %s). 실제 카메라가 아닙니다", ", ".join(map(str, config.camera.sample_faces)))

    try:
        window, _shutdown = build_window(config)
    except (ValueError, ImageStoreError, OSError) as exc:
        _show_fatal(f"프로그램을 시작하지 못했습니다.\n{exc}")
        return 3

    window.show()
    if selftest_ms is not None:
        if not check_runtime():
            return 4
        QTimer.singleShot(selftest_ms, app.quit)
    return app.exec()
