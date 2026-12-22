"""촬영과 미리보기를 화면과 다른 스레드에서 돌리는 작업자. 화면(Qt 위젯) 코드는 섞지 않는다."""
from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

import cv2
from PySide6.QtCore import QObject, Signal

from vision_inspection.camera import save_frame
from vision_inspection.heatmap import overlay_result
from vision_inspection.judge import ProductJudge
from vision_inspection.multi_camera import FACES, CameraSet, save_set
from vision_inspection.quality import QualityLimits, check_all, check_quality
from vision_inspection.widgets import to_qimage

log = logging.getLogger(__name__)
PREVIEW_INTERVAL = 0.01  # 미리보기 사이에 쉬는 시간(초). 화면이 못 그린 사진이 있으면 어차피 기다린다
QUALITY_INTERVAL = 0.5  # 미리보기에서 사진 품질(밝기, 초점)을 다시 보는 간격(초)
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


def fit_size(img, size: tuple[int, int] | None):
    """사진을 가로세로 비율을 지키면서 size(가로, 세로) 안에 들어가게 줄인다. 이미 작으면 그대로 둔다."""
    if not size or size[0] <= 0 or size[1] <= 0:
        return img
    h, w = img.shape[:2]
    scale = min(size[0] / w, size[1] / h)
    if scale >= 1:
        return img
    return cv2.resize(img, (max(round(w * scale), 1), max(round(h * scale), 1)),
                      interpolation=cv2.INTER_AREA)


class PreviewWorker(QObject):
    """검사 전에 카메라 위치와 조명을 맞출 수 있도록 5면 영상을 계속 보내 준다.

    면마다 따로 스레드를 돌려서, 한 면의 새 사진이 오는 대로 그 면만 화면에 보낸다.
    (5면을 한 묶음으로 기다리면 가장 늦은 카메라에 모두 맞춰져서 화면이 뚝뚝 끊긴다)
    """

    frame_ready = Signal(str, object, str, str)  # 면, Qt 이미지(없으면 None), 오류 문구, 품질 문제

    def __init__(self, cams: CameraSet, limits: QualityLimits | None = None) -> None:
        super().__init__()
        self.cams = cams
        self.limits = limits or QualityLimits()
        self._stop = threading.Event()
        self.paused = threading.Event()  # 검사 중, 판정 대기 중에는 멈춘다
        # 면마다: 화면이 아직 못 그린 사진이 있다 (쌓여서 지연되지 않게 그릴 때까지 기다린다)
        self.pending = {face: threading.Event() for face in FACES}
        # 면마다 카드에 사진이 보이는 크기(가로, 세로). 화면이 알려 주면 그 크기로 미리 줄여서 보낸다
        self.sizes: dict[str, tuple[int, int]] = {}
        self._threads: list[threading.Thread] = []

    def start(self) -> None:
        """면마다 스레드를 시작한다. (이 객체는 화면 스레드에 두고, 사진만 다른 스레드에서 보낸다)"""
        self._threads = [threading.Thread(target=self._run_face, args=(face,), daemon=True)
                         for face in FACES]
        for t in self._threads:
            t.start()

    def _run_face(self, face: str) -> None:
        """한 면의 최신 사진을 계속 찍어서 화면에 보낸다.

        화면 스레드가 할 일을 줄이려고, 이미지 변환과 품질 검사는 여기서 미리 해서 보낸다.
        """
        issue, checked_at = "", 0.0
        while not self._stop.is_set():
            if self.paused.is_set():
                self._stop.wait(0.005)
                continue
            try:
                frame, error = self.cams.capture_face(face, process=_shrink)
            except Exception:  # 어떤 오류든 이 면의 미리보기가 조용히 멈추지 않게
                log.exception("%s 면 미리보기 오류", face)
                frame, error = None, "미리보기 오류"
            image = None
            if frame is not None:
                image = to_qimage(fit_size(frame, self.sizes.get(face)))
                if time.monotonic() - checked_at >= QUALITY_INTERVAL:  # 품질은 자주 볼 필요가 없다
                    issue = check_quality(frame, self.limits) or ""
                    checked_at = time.monotonic()
            # 화면이 앞 사진을 아직 그리는 중이면 기다린다. (사진은 그 전에 미리 준비해 둔다)
            while self.pending[face].is_set() and not self._stop.is_set() and not self.paused.is_set():
                self._stop.wait(0.002)
            if not self.paused.is_set() and not self._stop.is_set():
                self.pending[face].set()
                self.frame_ready.emit(face, image, error or "", issue)
            # 사진이 없으면(연결 안 됨 등) 자주 다시 시도하지 않는다
            self._stop.wait(PREVIEW_INTERVAL if frame is not None else 0.5)

    def stop(self) -> None:
        """반복을 끝내고 스레드가 끝나기를 기다린다."""
        self._stop.set()
        for t in self._threads:
            t.join(timeout=5)
