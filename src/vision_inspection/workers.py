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
from vision_inspection.multi_camera import CameraSet, save_set
from vision_inspection.quality import QualityLimits, check_all

log = logging.getLogger(__name__)
PREVIEW_INTERVAL = 0.01  # 미리보기 사이에 쉬는 시간(초). 화면이 못 그린 사진이 있으면 어차피 기다린다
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
                # 사진 줄이기는 카메라마다 따로 병렬로 한다 (5장을 차례로 줄이면 50ms 넘게 걸린다)
                frames, errors = self.cams.capture(flush=1, backoff=True, process=_shrink)
                if not self.paused.is_set():
                    self.pending.set()
                    self.frame_ready.emit(frames, errors)
            self._stop.wait(PREVIEW_INTERVAL)

    def stop(self) -> None:
        """반복을 끝내게 한다."""
        self._stop.set()
