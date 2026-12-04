r"""실제 카메라 연결 점검: 설정 파일의 카메라 5대에 연결해서 상태, 초당 프레임 수, 화면 크기를 보여주고 사진 한 장씩 저장한다.

사용법 (PowerShell):
    python scripts\check_cameras.py                       # configs\config.local.yaml 사용
    python scripts\check_cameras.py --seconds 10 --out ..\vision-data\camera-check
    python scripts\check_cameras.py --scan-usb --out ..\vision-data\usb-scan   # USB 카메라 장치 번호 찾기

주소, 계정, 비밀번호는 출력하지 않는다. (화면 공유나 캡처를 해도 안전하도록)
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from vision_inspection.camera.factory import build_sources
from vision_inspection.config import ConfigError, load_config


def scan_usb(out: Path | None, max_index: int = 10) -> int:
    """USB 장치 번호 0~9 를 하나씩 열어 보고, 열리는 번호마다 사진 한 장을 저장한다. 사진을 보고 번호가 어느 면(카메라)인지 정한다."""
    from vision_inspection.camera.usb_source import open_usb_capture

    found = 0
    for index in range(max_index):
        capture = open_usb_capture(index)
        ok, image = capture.read() if capture.isOpened() else (False, None)
        for _ in range(4 if ok else 0):  # 처음 몇 장은 어둡게 나오는 카메라가 있어 몇 장 더 읽는다
            ok, image = capture.read()
        capture.release()
        if ok and image is not None:
            found += 1
            print(f"[열림] 장치 번호 {index}  화면 {image.shape[1]}x{image.shape[0]}")
            if out is not None:
                out.mkdir(parents=True, exist_ok=True)
                done, buf = cv2.imencode(".jpg", image)
                if done:
                    (out / f"device{index}.jpg").write_bytes(buf.tobytes())
        else:
            print(f"[없음] 장치 번호 {index}")
    print(f"열린 USB 카메라: {found}대" + (f"  (사진: {out})" if out is not None and found else ""))
    return 0 if found else 1


def main() -> int:
    """카메라에 연결해 일정 시간 동안 상태를 관찰하고 결과를 출력한다. 모두 정상이면 0, 아니면 1."""
    parser = argparse.ArgumentParser(description="카메라 5대 연결 점검")
    parser.add_argument("--config", type=Path, default=ROOT / "configs" / "config.local.yaml")
    parser.add_argument("--seconds", type=float, default=8.0, help="관찰 시간(초)")
    parser.add_argument("--out", type=Path, default=None, help="사진을 저장할 폴더(없으면 저장하지 않음)")
    parser.add_argument("--scan-usb", action="store_true", help="설정 없이 USB 카메라 장치 번호를 찾는다")
    args = parser.parse_args()
    if args.scan_usb:
        return scan_usb(args.out)

    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"설정 오류: {exc}")
        return 2

    sources = build_sources(config.camera)
    for source in sources:
        source.start()
    print(f"{args.seconds:.0f}초 동안 관찰합니다...")
    start = time.monotonic()
    counts = {s.face: 0 for s in sources}
    last_seen: dict[int, float] = {}
    while time.monotonic() - start < args.seconds:
        for source in sources:
            frame = source.latest_frame()
            if frame is not None and last_seen.get(source.face) != frame.received_at:
                last_seen[source.face] = frame.received_at
                counts[source.face] += 1
        time.sleep(0.01)

    elapsed = time.monotonic() - start
    all_ok = True
    print("-" * 56)
    for source in sources:
        frame = source.latest_frame()
        ok = source.state.value == "connected" and frame is not None
        all_ok &= ok
        size = f"{frame.image.shape[1]}x{frame.image.shape[0]}" if frame is not None else "-"
        print(f"[{'OK' if ok else '문제'}] 면 {source.face}  상태 {source.state.value:12s} 화면 {size:10s} 약 {counts[source.face] / elapsed:4.1f} 장/초")
        if ok and args.out is not None:
            args.out.mkdir(parents=True, exist_ok=True)
            ok_write, buf = cv2.imencode(".jpg", frame.image)
            if ok_write:
                (args.out / f"face{source.face}.jpg").write_bytes(buf.tobytes())
    for source in sources:
        source.stop()
    print("-" * 56)
    print("모든 카메라가 정상입니다." if all_ok else "연결되지 않은 카메라가 있습니다. 케이블, 전원, 주소, 계정을 확인하세요.")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
