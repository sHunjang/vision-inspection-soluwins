"""검사 화면의 동작. 모양(부품과 스타일)은 widgets.py, 카메라/저장 로직은 다른 파일에 있다."""
from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

import cv2
from PySide6.QtCore import QObject, Qt, QThread, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from vision_inspection.camera import save_frame
from vision_inspection.camera_dialog import CameraDialog
from vision_inspection.camera_scan import list_cameras
from vision_inspection.config import save_cameras
from vision_inspection.heatmap import overlay_result
from vision_inspection.help_tab import HelpTab
from vision_inspection.history_tab import HistoryTab
from vision_inspection.judge import FaceResult, ProductJudge, overall
from vision_inspection.model_tab import ModelTab
from vision_inspection.multi_camera import FACES, CameraSet, save_set
from vision_inspection.quality import QualityLimits, check_all
from vision_inspection.records import month_summary, read_record, today_summary, write_record
from vision_inspection.widgets import (
    FACE_NAMES,
    STYLE,
    Banner,
    DeviceCard,
    DonutCard,
    FaceCard,
    LastCard,
    RecentCard,
)

log = logging.getLogger(__name__)
PREVIEW_INTERVAL = 0.05  # 미리보기 갱신 간격(초). 실제로는 촬영 시간이 더해져 더 길다
PREVIEW_WIDTH = 960      # 미리보기 사진을 이 가로 크기로 줄여서 화면에 보낸다 (화면 처리 부담 감소)


class CaptureWorker(QObject):
    """카메라 촬영과 저장, AI 판정을 화면과 다른 스레드에서 한다. (촬영 중 화면이 멈추지 않게)"""

    done = Signal(dict, dict, str, dict, dict)  # 프레임, 오류, 저장 폴더, 면별 AI 결과, 품질 문제

    def __init__(self, cams: CameraSet, data_dir: Path, product: str,
                 judge: ProductJudge | None, limits: QualityLimits | None = None) -> None:
        super().__init__()
        self.cams = cams
        self.data_dir = data_dir
        self.product = product
        self.judge = judge
        self.limits = limits or QualityLimits()

    def run(self) -> None:
        """5면을 찍고 저장하고 AI 로 판정한 뒤 결과를 화면에 알린다."""
        frames, errors = self.cams.capture()
        stamp = time.strftime("%Y%m%d_%H%M%S")
        save_set(frames, self.data_dir, stamp)
        # 어둡거나 흐린 사진은 AI 에 넣지 않는다. (정상 제품도 NG 로 나오는 것을 막기 위해)
        issues = check_all(frames, self.limits)
        usable = {f: img for f, img in frames.items() if f not in issues}
        ai = self.judge.judge(self.product, usable) if self.judge else {}
        # NG 인 면은 이상 위치를 겹친 사진도 같은 폴더에 남긴다. (나중에 왜 NG 였는지 볼 수 있게)
        for face, r in ai.items():
            if r.result == "NG" and (overlay := overlay_result(frames[face], r)) is not None:
                save_frame(overlay, self.data_dir / stamp, f"{face}_heatmap.jpg")
        self.done.emit(frames, errors, str(self.data_dir / stamp), ai, issues)


def _shrink(img):
    """미리보기용으로 가로 PREVIEW_WIDTH 보다 크면 줄인다. (검사 촬영 사진은 원본 그대로 쓴다)"""
    h, w = img.shape[:2]
    if w <= PREVIEW_WIDTH:
        return img
    return cv2.resize(img, (PREVIEW_WIDTH, round(h * PREVIEW_WIDTH / w)), interpolation=cv2.INTER_AREA)


class PreviewWorker(QObject):
    """검사 전에 카메라 위치와 조명을 맞출 수 있도록 5면 영상을 계속 보내 준다."""

    frame_ready = Signal(dict, dict)  # 프레임, 오류

    def __init__(self, cams: CameraSet) -> None:
        super().__init__()
        self.cams = cams
        self._stop = threading.Event()
        self.paused = threading.Event()  # 검사 중, 판정 대기 중에는 멈춘다
        self.pending = threading.Event()  # 화면이 아직 못 그린 사진이 있다 (쌓여서 지연되지 않게 기다린다)

    def run(self) -> None:
        """멈추라고 할 때까지 일정 간격으로 빠르게 찍어서 화면에 보낸다."""
        while not self._stop.is_set():
            if self.pending.is_set():
                self._stop.wait(0.005)
                continue
            if not self.paused.is_set():
                frames, errors = self.cams.capture(flush=1, backoff=True)
                frames = {f: _shrink(img) for f, img in frames.items()}
                if not self.paused.is_set():
                    self.pending.set()
                    self.frame_ready.emit(frames, errors)
            self._stop.wait(PREVIEW_INTERVAL)

    def stop(self) -> None:
        """반복을 끝내게 한다."""
        self._stop.set()


class MainWindow(QMainWindow):
    """제품 선택 → 검사 시작 → 5면과 AI 결과 표시 → 사람이 OK/NG 확인."""

    def __init__(self, cams: CameraSet, data_dir: Path, products: list[str],
                 defect_types: list[str], db=None, judge: ProductJudge | None = None,
                 preview: bool = True, limits: QualityLimits | None = None,
                 config_path: Path | None = None) -> None:
        super().__init__()
        self.setWindowTitle("단자대 외관 검사")
        self.resize(1480, 860)
        self.setStyleSheet(STYLE)
        self.cams, self.data_dir, self.db, self.judge = cams, data_dir, db, judge
        self.config_path = config_path
        self.ai: dict = {}
        self.issues: dict[str, str] = {}
        self.limits = limits or QualityLimits()
        self.frames: dict = {}
        self.errors: dict[str, str] = {}
        self.folder: Path | None = None
        self._thread: QThread | None = None
        self._t0 = 0.0
        self._preview_thread: QThread | None = None
        self._preview: PreviewWorker | None = None

        # --- 왼쪽 사이드바: 제품 선택, 검사 시작, 현황, 카메라 상태
        self.product = QComboBox()
        self.product.setEditable(True)  # 목록에서 고르거나, 데이터 수집 때는 직접 입력
        self.product.addItems(products)
        self.product.setCurrentIndex(-1)
        self.product.lineEdit().setPlaceholderText("제품을 고르거나 직접 입력")
        self.start_btn = QPushButton("검사 시작  (F5)")
        self.start_btn.setObjectName("start")
        title = QLabel("단자대 외관 검사")
        title.setObjectName("appTitle")
        sub = QLabel("AI 기반 외관 검사 시스템")
        sub.setObjectName("appSub")
        caption = QLabel("제품")
        caption.setObjectName("caption")
        self.heat_toggle = QCheckBox("결함 위치 표시 (히트맵)")
        self.heat_toggle.setChecked(True)
        self.heat_toggle.setToolTip("AI가 이상하다고 본 위치를 NG인 면의 사진 위에 붉게 표시합니다")
        self.camera_btn = QPushButton("카메라 설정")
        self.camera_btn.setToolTip("면마다 어떤 카메라를 쓸지 이 PC에서 찾아 고릅니다")
        self.camera_btn.setEnabled(config_path is not None)
        self.last = LastCard()
        self.today = DonutCard("오늘 검사")
        self.month = DonutCard("이번 달 검사")
        self.devices = DeviceCard(FACES)
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(310)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(14, 16, 14, 14)
        side.setSpacing(10)
        side.addWidget(title)
        side.addWidget(sub)
        side.addSpacing(6)
        side.addWidget(caption)
        side.addWidget(self.product)
        side.addWidget(self.start_btn)
        side.addWidget(self.heat_toggle)
        side.addWidget(self.camera_btn)
        side.addSpacing(4)
        side.addWidget(self.last)
        side.addWidget(self.today)
        side.addWidget(self.month)
        side.addWidget(self.devices)
        side.addStretch(1)

        # --- 오른쪽: 결과 배너, 5면 카드 + 최근 기록 (3칸 x 2줄), 아래 OK/NG
        self.banner = Banner()
        self.cards = {face: FaceCard(face) for face in FACES}
        self.recent = RecentCard()
        grid = QGridLayout()
        grid.setSpacing(10)
        for i, face in enumerate(FACES):
            grid.addWidget(self.cards[face], i // 3, i % 3)
        grid.addWidget(self.recent, 1, 2)
        for c in range(3):
            grid.setColumnStretch(c, 1)
        for r in range(2):
            grid.setRowStretch(r, 1)

        self.status = QLabel("제품을 고르고 [검사 시작]을 누르세요.")
        self.status.setObjectName("status")
        self.defects = [QCheckBox(d) for d in defect_types]
        self.ok_btn = QPushButton("OK  (F6)")
        self.ok_btn.setObjectName("ok")
        self.ng_btn = QPushButton("NG  (F7)")
        self.ng_btn.setObjectName("ng")
        chips = QHBoxLayout()
        chips.setSpacing(4)
        label = QLabel("불량 유형 (NG일 때)")
        label.setObjectName("caption")
        chips.addWidget(label)
        for c in self.defects:
            chips.addWidget(c)
        chips.addStretch(1)
        bottom = QHBoxLayout()
        bottom.addLayout(chips, 1)
        bottom.addWidget(self.ok_btn)
        bottom.addWidget(self.ng_btn)
        self._set_judge_enabled(False)

        right = QVBoxLayout()
        right.setSpacing(10)
        right.addWidget(self.banner)
        right.addLayout(grid, 1)
        right.addWidget(self.status)
        right.addLayout(bottom)

        root = QHBoxLayout()
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(14)
        root.addWidget(sidebar)
        root.addLayout(right, 1)
        inspection_page = QWidget()
        inspection_page.setObjectName("root")
        inspection_page.setLayout(root)
        self.history_tab = HistoryTab(data_dir)
        self.model_tab = ModelTab(judge.models_dir if judge is not None else None, data_dir, judge)
        self.tabs = QTabWidget()
        self.tabs.addTab(inspection_page, "검사")
        self.tabs.addTab(self.history_tab, "이력 조회")
        self.tabs.addTab(self.model_tab, "모델")
        self.tabs.addTab(HelpTab(), "사용법")
        self.tabs.currentChanged.connect(self._on_tab_changed)
        wrapper = QWidget()
        wrapper.setObjectName("root")
        wl = QVBoxLayout(wrapper)
        wl.setContentsMargins(0, 8, 0, 0)
        wl.addWidget(self.tabs)
        self.setCentralWidget(wrapper)

        self.start_btn.clicked.connect(self.start_inspection)
        self.heat_toggle.toggled.connect(lambda _: self._show_result_frames())
        self.camera_btn.clicked.connect(self.choose_cameras)
        self.ok_btn.clicked.connect(lambda: self.judge_result("OK"))
        self.ng_btn.clicked.connect(lambda: self.judge_result("NG"))
        for key, slot in (("F5", self.start_inspection),
                          ("F6", lambda: self.judge_result("OK")),
                          ("F7", lambda: self.judge_result("NG"))):
            QShortcut(QKeySequence(key), self, activated=slot)

        self.refresh_stats()
        if preview:
            self.start_preview()

    def _on_tab_changed(self, index: int) -> None:
        """이력·모델 탭을 열 때마다 최신 내용으로 새로 읽는다."""
        if index != 0:
            self._pause_preview(True)  # 검사 화면이 아닐 때는 카메라 미리보기를 쉰다
            (self.history_tab if index == 1 else self.model_tab).refresh()
        elif self.folder is None and self._thread is None:
            self._pause_preview(False)

    # ---------- 미리보기
    def start_preview(self) -> None:
        """실시간 미리보기를 시작한다."""
        self._preview = PreviewWorker(self.cams)
        self._preview_thread = QThread()
        self._preview.moveToThread(self._preview_thread)
        self._preview_thread.started.connect(self._preview.run)
        self._preview.frame_ready.connect(self.on_preview)
        self._preview_thread.start()

    def on_preview(self, frames: dict, errors: dict) -> None:
        """미리보기 영상을 카드에 보여 준다. (검사 결과를 보여 주는 동안에는 건드리지 않는다)"""
        try:
            self._show_preview(frames, errors)
        finally:
            if self._preview is not None:
                self._preview.pending.clear()  # 다 그렸으니 다음 사진을 받아도 된다

    def _show_preview(self, frames: dict, errors: dict) -> None:
        if self.folder is not None or self._thread is not None:
            return
        issues = check_all(frames, self.limits)
        for face, card in self.cards.items():
            if face in frames:
                card.set_frame(frames[face])
                card.set_connected(True)
                card.set_quality(issues.get(face))   # 조명, 초점을 맞출 때 바로 보이도록
                self.devices.set_state(face, True)
            else:
                card.set_message(errors.get(face, "카메라 없음"))
                card.set_connected(False, errors.get(face, ""))
                self.devices.set_state(face, False)

    def closeEvent(self, event) -> None:
        """창을 닫을 때 미리보기 스레드를 정리한다."""
        if self._preview is not None:
            self._preview.stop()
            self._preview_thread.quit()
            self._preview_thread.wait(3000)
        super().closeEvent(event)

    def choose_cameras(self) -> None:
        """카메라 설정 창: 연결된 카메라를 찾아 면마다 고르게 하고, 저장한 뒤 다시 연결한다."""
        if self.config_path is None:
            return
        self._pause_preview(True)
        self.cams.close()  # 쓰는 중인 카메라는 검색에서 안 보이므로 먼저 닫는다
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            found = list_cameras()
        finally:
            QApplication.restoreOverrideCursor()
        dialog = CameraDialog(self.cams.sources, found, self)
        sources = self.cams.sources
        if dialog.exec():
            sources = dialog.sources()
            try:
                save_cameras(self.config_path, sources)
            except OSError as e:
                log.error("카메라 설정 저장 실패: %s", e)
                self.status.setText(f"카메라 설정을 파일에 저장하지 못했습니다: {e}")
        self.cams.set_sources(sources)
        self._pause_preview(False)
        self.status.setText(f"카메라 설정 적용: {len(sources)}면 연결 시도")

    def _pause_preview(self, paused: bool) -> None:
        if self._preview is not None:
            (self._preview.paused.set if paused else self._preview.paused.clear)()

    # ---------- 검사
    def _set_judge_enabled(self, on: bool) -> None:
        for w in (self.ok_btn, self.ng_btn, *self.defects):
            w.setEnabled(on)

    def refresh_stats(self) -> None:
        """오늘 현황 카드를 새로 고친다."""
        today = today_summary(self.data_dir)
        self.today.update_stats(today)
        self.month.update_stats(month_summary(self.data_dir))
        self.last.update_last(today["recent"])
        self.recent.update_recent(today["recent"])

    def start_inspection(self) -> None:
        """검사 시작: 다른 스레드에서 촬영을 시작한다."""
        if self._thread is not None or not self.start_btn.isEnabled():
            return
        if not self.product.currentText().strip():
            self.status.setText("제품을 먼저 고르거나 입력하세요.")
            return
        self.start_btn.setEnabled(False)
        self._set_judge_enabled(False)
        self.folder = None
        self._pause_preview(True)
        for card in self.cards.values():
            card.set_result(None)
        self.banner.show_state("busy", "촬영 중...")
        self.status.setText("5면을 촬영하고 AI가 판정하는 중입니다.")
        self._t0 = time.perf_counter()
        self._thread = QThread()
        self._worker = CaptureWorker(
            self.cams, self.data_dir, self.product.currentText().strip(), self.judge, self.limits)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.done.connect(self.on_captured)
        self._worker.done.connect(self._thread.quit)
        self._thread.finished.connect(self._on_thread_finished)
        self._thread.start()

    def _on_thread_finished(self) -> None:
        self._thread = None

    def on_captured(self, frames: dict, errors: dict, folder: str, ai: dict | None = None,
                    issues: dict | None = None) -> None:
        """촬영이 끝나면 5면과 AI 결과를 보여 주고 사람의 판정을 기다린다."""
        self.errors, self.folder, self.ai = errors, Path(folder), ai or {}
        self.issues = issues or {}
        self.frames = frames
        for face, card in self.cards.items():
            if face in frames:
                card.set_frame(self._frame_to_show(face))
                card.set_connected(True)
                self.devices.set_state(face, True)
            else:
                card.set_message(errors.get(face, "촬영 실패"))
                card.set_connected(False, errors.get(face, ""))
                self.devices.set_state(face, False)
            if face in self.issues:
                card.set_quality(self.issues[face])
            elif face in self.ai:
                card.set_result(self.ai[face].result, self.ai[face].score)
            elif face in frames:
                card.set_no_model()
        total = overall(self.ai)
        if self.issues:
            names = ", ".join(f"{FACE_NAMES[f]}({why})" for f, why in self.issues.items())
            self.banner.show_state("busy", f"촬영 품질 확인 필요  ·  {names}")
        elif total is None:
            self.banner.show_state("none", "AI 모델 없음  ·  사람이 판정하세요")
        else:
            self.banner.show_state(total.lower(), f"AI 판정  {total}")
        sec = time.perf_counter() - self._t0
        bad = f" / 실패: {', '.join(FACE_NAMES[f] for f in errors)}" if errors else ""
        if self.issues:
            bad += " / 품질 문제로 AI 판정에서 뺀 면: " + ", ".join(FACE_NAMES[f] for f in self.issues)
        self.status.setText(
            f"촬영·판정 {sec:.2f}초{bad}. {self.ai_summary()} 확인 후 OK 또는 NG를 눌러 기록하세요.")
        self._set_judge_enabled(True)
        self.start_btn.setEnabled(True)

    def _frame_to_show(self, face: str):
        """결과 화면에 보여 줄 사진. 히트맵이 켜져 있고 NG 인 면이면 이상 위치를 겹친 사진."""
        frame = self.frames[face]
        r: FaceResult | None = self.ai.get(face)
        if self.heat_toggle.isChecked() and r is not None and r.result == "NG":
            overlay = overlay_result(frame, r)
            if overlay is not None:
                return overlay
        return frame

    def _show_result_frames(self) -> None:
        """히트맵 표시를 켜고 끌 때, 판정 대기 중인 사진을 다시 그린다."""
        if self.folder is None:
            return
        for face, card in self.cards.items():
            if face in self.frames:
                card.set_frame(self._frame_to_show(face))

    def ai_summary(self) -> str:
        """AI 결과를 한 줄로 만든다. 예: AI 판정 NG (앞 OK 117, 위 NG 193)"""
        total = overall(self.ai)
        if total is None:
            return "AI 모델 없음(사람이 판정)."
        parts = ", ".join(
            f"{FACE_NAMES[f]} {r.result} {r.score:.0f}" for f, r in self.ai.items())
        slots = ", ".join(f"{FACE_NAMES[f]} {s.label}" for f, r in self.ai.items()
                          for s in r.slot_failures or [])
        extra = f" 번호 스티커 의심: {slots}." if slots else ""
        return f"AI 판정 {total} ({parts}).{extra}"

    def _differs(self, human: str) -> str:
        """AI 와 사람의 판정이 다르면 알려 준다."""
        ai = overall(self.ai)
        return f" (AI는 {ai}, 사람은 {human}: 다르게 기록됨)" if ai and ai != human else ""

    def judge_result(self, result: str) -> None:
        """OK/NG 버튼: 사람의 최종 판정을 기록한다."""
        if self.folder is None:
            return
        types = [c.text() for c in self.defects if c.isChecked()]
        if result == "NG" and not types:
            self.status.setText("NG는 불량 유형을 하나 이상 체크하세요.")
            return
        write_record(
            self.folder, self.product.currentText().strip(), result, types, self.errors,
            overall(self.ai), {f: round(r.score, 2) for f, r in self.ai.items()},
            {f: {"version": r.model_version, "threshold": round(r.threshold, 2),
                 **({"slot_ng": [s.label for s in r.slot_failures]} if r.slot_failures else {})}
             for f, r in self.ai.items()},
            self.issues)
        note = ""
        if self.db is not None and not self.db.save(self.folder, read_record(self.folder)):
            note = " (DB 저장 실패: 파일에는 저장됨, 나중에 다시 올립니다)"
        differs = self._differs(result)
        for c in self.defects:
            c.setChecked(False)
        self._set_judge_enabled(False)
        self.folder = None
        for card in self.cards.values():
            card.set_result(None)
        self.banner.show_state("idle", f"{result} 기록 완료  ·  다음 제품을 놓고 [검사 시작]")
        self.status.setText(f"{result} 기록 완료{note}{differs}.")
        self.refresh_stats()
        self._pause_preview(False)
