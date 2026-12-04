"""카메라 5대를 묶어서 관리한다. 한 대가 끊겨도 나머지는 계속 동작한다.

핵심 기능은 snapshot(): 촬영 시점에 5대의 최신 프레임을 한꺼번에 가져가되,
**오래된 프레임(지연된 화면)은 인정하지 않는다.** RTSP 카메라는 버퍼 때문에 몇 초 전 화면을 줄 수 있고,
그 화면으로 검사하면 다른 제품을 판정하는 사고가 나기 때문이다.
설계 근거: docs/design/modules.md 4장
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from vision_inspection.camera.base import Frame, FrameSource, SourceState
from vision_inspection.domain.models import NUM_FACES

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Snapshot:
    """촬영 결과. 쓸 수 있는 프레임과, 못 쓴 면의 이유."""

    frames: dict[int, Frame] = field(default_factory=dict)
    problems: dict[int, str] = field(default_factory=dict)

    @property
    def complete(self) -> bool:
        """5면 모두 쓸 수 있는 프레임이 있는가."""
        return not self.problems and len(self.frames) == NUM_FACES

    def problem_text(self) -> str:
        """화면과 로그에 보여줄 문제 요약. 문제가 없으면 빈 문자열."""
        return "; ".join(f"면{face}: {reason}" for face, reason in sorted(self.problems.items()))


class CameraManager:
    """프레임 공급원 여러 개(면 1~5)를 한꺼번에 시작, 정지, 촬영한다."""

    def __init__(
        self,
        sources: Sequence[FrameSource],
        max_frame_age_ms: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """sources 는 면마다 하나씩. max_frame_age_ms 보다 오래된 프레임은 촬영에 쓰지 않는다."""
        faces = [s.face for s in sources]
        if sorted(faces) != list(range(1, NUM_FACES + 1)):
            raise ValueError(f"면 1~{NUM_FACES}번 공급원이 하나씩 필요합니다 (입력: {sorted(faces)})")
        if max_frame_age_ms <= 0:
            raise ValueError(f"max_frame_age_ms 는 0보다 커야 합니다: {max_frame_age_ms}")
        self._sources = {s.face: s for s in sources}
        self._max_age = max_frame_age_ms / 1000.0
        self._clock = clock

    def start_all(self) -> None:
        """모든 공급원을 시작한다. 한 대가 실패해도 나머지는 계속 시작한다."""
        for face, source in sorted(self._sources.items()):
            try:
                source.start()
            except Exception:
                logger.exception("면 %d 카메라를 시작하지 못했습니다", face)

    def stop_all(self) -> None:
        """모든 공급원을 멈춘다. 한 대가 실패해도 나머지는 계속 멈춘다."""
        for face, source in sorted(self._sources.items()):
            try:
                source.stop()
            except Exception:
                logger.exception("면 %d 카메라를 멈추는 중 오류", face)

    def states(self) -> dict[int, SourceState]:
        """면별 연결 상태. 화면의 카메라 상태 표시에 쓴다."""
        return {face: source.state for face, source in sorted(self._sources.items())}

    def snapshot(self) -> Snapshot:
        """5대의 최신 프레임을 같은 순간에 가깝게 가져온다. 쓸 수 없는 면은 이유와 함께 problems 에 담긴다."""
        now = self._clock()  # 기준 시각을 한 번만 정해서 모든 면에 같은 기준을 적용한다
        frames: dict[int, Frame] = {}
        problems: dict[int, str] = {}

        for face, source in sorted(self._sources.items()):
            frame = source.latest_frame()
            if source.state is not SourceState.CONNECTED:
                problems[face] = "연결 끊김"
            elif frame is None:
                problems[face] = "아직 화면을 받지 못함"
            elif frame.age_seconds(now) > self._max_age:
                problems[face] = f"화면이 오래됨 ({frame.age_seconds(now) * 1000:.0f}ms 전)"
            else:
                frames[face] = frame

        if problems:
            logger.warning("촬영에 쓸 수 없는 면: %s", "; ".join(f"면{f}: {r}" for f, r in sorted(problems.items())))
        return Snapshot(frames=frames, problems=problems)
