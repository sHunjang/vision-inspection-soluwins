"""camera/manager.py, factory.py 테스트: 5대 관리, 오래된 프레임 거부, 한 대 장애 격리."""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from fakes import StaticSource, make_frame

from vision_inspection.camera.base import SourceState
from vision_inspection.camera.factory import build_sources, resolve_sample_path
from vision_inspection.camera.file_source import FileSource
from vision_inspection.camera.manager import CameraManager
from vision_inspection.camera.sample_media import write_sample_media
from vision_inspection.config import CameraConfig

NOW = 1000.0  # 가짜 시계의 현재 시각(초)


def _sources(overrides: dict | None = None):
    """5면 모두 '지금 막 받은' 정상 프레임을 가진 가짜 공급원들. overrides={면: 공급원}으로 일부를 바꾼다."""
    result = {face: StaticSource(face, make_frame(NOW - 0.05)) for face in range(1, 6)}
    result.update(overrides or {})
    return list(result.values())


def _manager(sources, max_age_ms=500):
    """시계를 NOW 로 고정한 관리자."""
    return CameraManager(sources, max_frame_age_ms=max_age_ms, clock=lambda: NOW)


# ---------- 만들기 ----------

def test_requires_exactly_faces_1_to_5():
    """면 1~5가 하나씩 아니면 거부된다."""
    with pytest.raises(ValueError):
        _manager([StaticSource(1), StaticSource(2)])
    with pytest.raises(ValueError):
        _manager([StaticSource(f) for f in (1, 2, 3, 4, 4)])


def test_invalid_max_age():
    """허용 나이가 0 이하이면 거부된다."""
    with pytest.raises(ValueError):
        _manager(_sources(), max_age_ms=0)


# ---------- 촬영 ----------

def test_snapshot_complete_when_all_fresh():
    """5면 모두 신선하면 완전한 촬영이다."""
    snap = _manager(_sources()).snapshot()
    assert snap.complete
    assert sorted(snap.frames) == [1, 2, 3, 4, 5]
    assert snap.problems == {}
    assert snap.problem_text() == ""


def test_stale_frame_rejected():
    """허용 시간보다 오래된 프레임은 쓰지 않고 이유를 알린다. (지연된 화면으로 검사하는 사고 방지)"""
    stale = StaticSource(3, make_frame(NOW - 2.0))
    snap = _manager(_sources({3: stale})).snapshot()
    assert not snap.complete
    assert 3 not in snap.frames
    assert "오래됨" in snap.problems[3]
    assert "2000ms" in snap.problems[3]
    assert sorted(snap.frames) == [1, 2, 4, 5]  # 나머지 면은 정상


def test_age_boundary():
    """허용 시간 이내면 통과, 넘으면 거부된다."""
    ok = _manager(_sources({2: StaticSource(2, make_frame(NOW - 0.4))}), max_age_ms=500).snapshot()
    assert ok.complete
    bad = _manager(_sources({2: StaticSource(2, make_frame(NOW - 0.6))}), max_age_ms=500).snapshot()
    assert 2 in bad.problems


def test_disconnected_camera_rejected_even_with_fresh_frame():
    """연결이 끊긴 카메라는 마지막 프레임이 신선해 보여도 쓰지 않는다."""
    cam = StaticSource(4, make_frame(NOW - 0.01), state=SourceState.DISCONNECTED)
    snap = _manager(_sources({4: cam})).snapshot()
    assert snap.problems == {4: "연결 끊김"}


def test_no_frame_yet():
    """연결은 됐지만 아직 화면을 못 받았으면 쓰지 않는다."""
    snap = _manager(_sources({5: StaticSource(5, None)})).snapshot()
    assert "받지 못함" in snap.problems[5]


def test_multiple_problems_reported_together():
    """여러 면이 동시에 문제여도 모두 알린다."""
    snap = _manager(
        _sources({1: StaticSource(1, None, SourceState.CONNECTING), 3: StaticSource(3, make_frame(NOW - 9))})
    ).snapshot()
    assert sorted(snap.problems) == [1, 3]
    text = snap.problem_text()
    assert "면1" in text and "면3" in text


def test_snapshot_uses_single_reference_time():
    """모든 면을 같은 기준 시각으로 판단한다. (시계를 한 번만 읽는다)"""
    reads = []

    def clock():
        reads.append(1)
        return NOW

    CameraManager(_sources(), 500, clock=clock).snapshot()
    assert len(reads) == 1


# ---------- 시작과 정지 ----------

def test_start_continues_after_one_failure():
    """한 대가 시작에 실패해도 나머지는 시작된다."""
    broken = StaticSource(2, make_frame(NOW))
    broken.fail_on_start = True
    sources = _sources({2: broken})
    _manager(sources).start_all()
    assert [s.started for s in sources] == [True, False, True, True, True]


def test_stop_continues_after_one_failure():
    """한 대가 정지에 실패해도 나머지는 정지된다."""
    broken = StaticSource(1, make_frame(NOW))
    broken.fail_on_stop = True
    sources = _sources({1: broken})
    _manager(sources).stop_all()
    assert [s.stopped for s in sources] == [False, True, True, True, True]


def test_states_by_face():
    """면별 상태를 면 번호 순서로 돌려준다."""
    states = _manager(_sources({2: StaticSource(2, None, SourceState.DISCONNECTED)})).states()
    assert list(states) == [1, 2, 3, 4, 5]
    assert states[2] is SourceState.DISCONNECTED
    assert states[1] is SourceState.CONNECTED


# ---------- 샘플 공급원과 함께 ----------

def test_with_real_file_sources_one_outage_isolated(tmp_path):
    """실제 샘플 공급원 5개로: 정상이면 완전한 촬영, 한 대가 끊기면 그 면만 빠지고 나머지는 계속 동작한다."""
    write_sample_media(tmp_path, count=2, size=(30, 40))
    sources = [FileSource(f, tmp_path / f"face{f}", fps=100.0, reconnect_interval=0.05) for f in range(1, 6)]
    manager = CameraManager(sources, max_frame_age_ms=300)
    manager.start_all()
    try:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not manager.snapshot().complete:
            time.sleep(0.02)
        assert manager.snapshot().complete

        sources[2].simulate_outage(True)  # 면3 카메라 끊김
        time.sleep(0.5)
        snap = manager.snapshot()
        assert list(snap.problems) == [3]
        assert sorted(snap.frames) == [1, 2, 4, 5]

        sources[2].simulate_outage(False)  # 복구
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not manager.snapshot().complete:
            time.sleep(0.02)
        assert manager.snapshot().complete
    finally:
        manager.stop_all()


# ---------- 공급원 만들기 ----------

def _camera_config(mode: str, sample_dir: Path | None) -> CameraConfig:
    """테스트용 카메라 설정."""
    return CameraConfig(
        mode=mode, username="u", password="p", hosts=tuple("h" * 1 for _ in range(5)),
        rtsp_port=554, rtsp_path="/s", max_frame_age_ms=500, sample_dir=sample_dir,
    )


def test_build_sources_file_mode(tmp_path):
    """file 모드는 면 1~5번 FileSource 를 만든다."""
    write_sample_media(tmp_path, count=1, size=(20, 30))
    sources = build_sources(_camera_config("file", tmp_path))
    assert [s.face for s in sources] == [1, 2, 3, 4, 5]
    assert all(isinstance(s, FileSource) for s in sources)


def test_build_sources_missing_samples_still_builds(tmp_path):
    """샘플이 없어도 공급원은 만들어진다. (실제 카메라가 꺼져 있는 상황처럼 '끊김'으로 보인다)"""
    sources = build_sources(_camera_config("file", tmp_path / "없는폴더"))
    assert len(sources) == 5


def test_build_sources_rtsp_makes_five_sources():
    """rtsp 모드는 hosts 5개로 RTSP 공급원 5개를 만든다. (연결은 start() 때 하므로 카메라가 없어도 만들어진다)"""
    sources = build_sources(_camera_config("rtsp", None))
    assert [s.face for s in sources] == [1, 2, 3, 4, 5]
    assert all(s.state is SourceState.STOPPED for s in sources)


def test_resolve_sample_path_priority(tmp_path):
    """폴더가 있으면 폴더를, 없으면 face<N> 이름의 파일을 찾는다."""
    (tmp_path / "face1").mkdir()
    (tmp_path / "face2.mp4").write_bytes(b"x")
    assert resolve_sample_path(tmp_path, 1) == tmp_path / "face1"
    assert resolve_sample_path(tmp_path, 2) == tmp_path / "face2.mp4"
    assert resolve_sample_path(tmp_path, 3) == tmp_path / "face3"
