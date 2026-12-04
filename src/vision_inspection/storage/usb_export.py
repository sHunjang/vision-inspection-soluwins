"""USB 백업(A)과 운반(B). (설계: docs/design/overview.md 6장, docs/requirements.md F-USB-1~3)

- 백업(A): 새 이미지, 아직 DB로 못 보낸 대기열, DB 덤프(pg_dump)를 USB 로 복사한다.
- 운반(B): 기간을 정해 이미지와 라벨 목록(manifest.csv)을 USB 로 내보낸다. 개발 PC 의 학습 데이터 준비(4단계)용.

원칙
- USB 문제가 검사를 멈추게 하지 않는다. 이 파일의 동작은 사람이 버튼을 눌렀을 때만, 검사와 별개로 실행된다.
- 복사는 '.part' 임시 파일에 쓰고 디스크에 반영한 뒤 이름을 바꾸고, 크기를 원본과 비교해 확인한다.
- 이미 같은 크기로 복사된 파일은 건너뛴다. (중간에 USB 를 뽑았어도 다시 실행하면 이어서 된다)
- 이 파일은 원본(이미지 루트, 대기열)을 읽기만 한다. 원본을 지우거나 옮기지 않는다.
"""

from __future__ import annotations

import csv
import glob
import logging
import os
import shutil
import subprocess
import threading
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path

from vision_inspection.config import DatabaseConfig
from vision_inspection.domain.usb import ExportRow, UsbError, UsbResult
from vision_inspection.storage.history_repository import PostgresHistory

logger = logging.getLogger(__name__)

BACKUP_DIR = "vision-backup"
EXPORT_DIR = "vision-export"
PART_SUFFIX = ".part"
PROGRESS_EVERY = 25  # 이만큼 처리할 때마다 진행 상황을 알린다
MAX_CONSECUTIVE_FAILURES = 5  # 연속으로 이만큼 실패하면 USB 가 빠진 것으로 보고 멈춘다
MAX_WARNINGS = 20  # 결과에 담을 실패 설명의 최대 개수 (나머지는 로그에만)
DUMP_TIMEOUT_SECONDS = 900
MANIFEST_NAME = "manifest.csv"
MANIFEST_HEADER = ("inspection_id", "product_id", "started_at", "face", "rel_path", "human_result", "defect_type", "ai_result", "note")

Progress = Callable[[str], None]


def find_pg_dump() -> str | None:
    """pg_dump 실행 파일을 찾는다. PATH 가 먼저, 없으면 기본 설치 위치(가장 높은 버전). 없으면 None."""
    found = shutil.which("pg_dump")
    if found:
        return found
    candidates = sorted(glob.glob(r"C:\Program Files\PostgreSQL\*\bin\pg_dump.exe"), reverse=True)
    return candidates[0] if candidates else None


def _same_size(src: Path, dst: Path) -> bool:
    """dst 가 있고 src 와 크기가 같은지."""
    try:
        return dst.stat().st_size == src.stat().st_size
    except OSError:
        return False


def _copy_verified(src: Path, dst: Path) -> bool:
    """src 를 dst 로 안전하게 복사한다. 새로 복사했으면 True, 이미 같은 크기로 있어서 건너뛰었으면 False.
    실패하면 OSError(크기 불일치 포함)를 낸다."""
    if _same_size(src, dst):
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    part = dst.with_name(dst.name + PART_SUFFIX)
    try:
        shutil.copyfile(src, part)
        with part.open("rb+") as f:
            os.fsync(f.fileno())  # USB 는 쓰기 캐시가 있으므로 실제로 반영시킨다
        if not _same_size(src, part):  # 이름을 바꾸기 전에 확인해서, 잘못된 파일이 '정상 파일'로 남지 않게 한다
            raise OSError(f"복사 후 크기가 다릅니다: {dst.name}")
        os.replace(part, dst)
    except OSError:
        part.unlink(missing_ok=True)
        raise
    return True


class UsbExporter:
    """USB 백업과 운반을 실행한다. 한 번에 하나만 실행할 수 있다."""

    def __init__(
        self,
        usb_root: Path | None,
        image_root: Path,
        outbox_dir: Path,
        db_config: DatabaseConfig,
        history: PostgresHistory,
    ) -> None:
        """usb_root 가 None 이면 USB 기능을 쓰지 않는 설정이다."""
        self._usb_root = usb_root
        self._image_root = image_root
        self._outbox_dir = outbox_dir
        self._db = db_config
        self._history = history
        self._cancel = threading.Event()
        self._busy = threading.Lock()

    # ------------------------------------------------------------------ 상태

    def status_text(self) -> str:
        """상태 표시용 글자: 설정 없음 '-', 미연결 'F: 없음', 연결 'F: 연결됨'."""
        if self._usb_root is None:
            return "-"
        label = self._usb_root.drive or str(self._usb_root)
        return f"{label} 연결됨" if self._usb_root.is_dir() else f"{label} 없음"

    def cancel(self) -> None:
        """실행 중인 작업을 가능한 빨리 멈추게 한다. (프로그램을 닫을 때, 또는 사용자가 누를 때)"""
        self._cancel.set()

    def _require_usb(self) -> Path:
        """USB 폴더를 확인해 돌려준다. 설정이 없거나 연결되어 있지 않으면 UsbError."""
        if self._usb_root is None:
            raise UsbError("USB 위치가 설정되어 있지 않습니다. config.local.yaml 의 usb.path 를 확인하세요")
        if not self._usb_root.is_dir():
            raise UsbError(f"USB({self._usb_root})를 찾을 수 없습니다. 연결을 확인하세요")
        return self._usb_root

    # ------------------------------------------------------------------ 백업 (A)

    def backup(self, progress: Progress | None = None) -> UsbResult:
        """이미지, 대기열, DB 덤프를 USB 로 복사한다. 시작할 수 없으면 UsbError."""
        usb = self._require_usb()
        notify = progress or (lambda _text: None)
        if not self._busy.acquire(blocking=False):
            raise UsbError("다른 USB 작업이 실행 중입니다")
        self._cancel.clear()
        try:
            target = usb / BACKUP_DIR
            result = UsbResult("백업")
            files = self._files_to_back_up(target)
            self._check_space(usb, sum(src.stat().st_size for src, _ in files if src.exists()))
            self._copy_all(files, result, notify)
            if not result.cancelled:
                notify("DB 백업 중")
                self._dump_database(target / "db", result)
            logger.info("USB 백업: %s", result.summary())
            return result
        finally:
            self._busy.release()

    def _files_to_back_up(self, target: Path) -> list[tuple[Path, Path]]:
        """(원본, 복사할 곳) 목록. 이미지는 images/, 대기열(보관 폴더 포함)은 outbox/ 아래로 간다."""
        pairs: list[tuple[Path, Path]] = []
        for root, dest_name in ((self._image_root, "images"), (self._outbox_dir, "outbox")):
            if not root.is_dir():
                continue
            for src in root.rglob("*"):
                if src.is_file() and not src.name.endswith((".tmp", PART_SUFFIX)):
                    pairs.append((src, target / dest_name / src.relative_to(root)))
        return pairs

    def _dump_database(self, out_dir: Path, result: UsbResult) -> None:
        """pg_dump 로 DB 를 USB 에 저장한다. 실패해도 이미지 백업 결과는 유지하고 경고로만 남긴다."""
        exe = find_pg_dump()
        if exe is None:
            result.warnings.append("pg_dump 를 찾지 못해 DB 백업은 건너뛰었습니다 (PostgreSQL 클라이언트 설치 필요)")
            logger.warning("pg_dump 없음: DB 백업 건너뜀")
            return
        out_dir.mkdir(parents=True, exist_ok=True)
        final = out_dir / f"vision_{datetime.now():%Y%m%d_%H%M%S}.dump"
        part = final.with_name(final.name + PART_SUFFIX)
        cfg = self._db
        # 비밀번호는 명령줄에 쓰지 않고 환경 변수로만 넘긴다. (프로세스 목록에 보이지 않게)
        env = {**os.environ, "PGPASSWORD": cfg.password, "PGSSLMODE": cfg.sslmode}
        command = [exe, "-h", cfg.host, "-p", str(cfg.port), "-U", cfg.user, "-d", cfg.name, "-Fc", "-f", str(part)]
        try:
            done = subprocess.run(
                command, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=DUMP_TIMEOUT_SECONDS, stdin=subprocess.DEVNULL, check=False,
            )
            if done.returncode != 0:
                raise OSError((done.stderr or "").strip().splitlines()[-1] if done.stderr.strip() else f"종료 코드 {done.returncode}")
            os.replace(part, final)
            result.total_bytes += final.stat().st_size
        except (OSError, subprocess.SubprocessError) as exc:
            part.unlink(missing_ok=True)
            result.warnings.append(f"DB 백업에 실패했습니다: {exc}")
            logger.warning("pg_dump 실패: %s", exc)

    # ------------------------------------------------------------------ 운반 (B)

    def export(self, date_from: date, date_to: date, progress: Progress | None = None, confirmed_only: bool = True) -> UsbResult:
        """기간 안의 이미지와 manifest.csv 를 USB 로 내보낸다. 시작할 수 없으면 UsbError."""
        usb = self._require_usb()
        if date_from > date_to:
            raise UsbError("시작 날짜가 끝 날짜보다 늦습니다")
        notify = progress or (lambda _text: None)
        if not self._busy.acquire(blocking=False):
            raise UsbError("다른 USB 작업이 실행 중입니다")
        self._cancel.clear()
        try:
            notify("목록을 읽는 중")
            try:
                rows = self._history.export_rows(date_from, date_to, confirmed_only)
            except Exception as exc:  # HistoryError 등. 화면에는 한국어 메시지로 전달한다
                raise UsbError(str(exc)) from exc
            if not rows:
                raise UsbError("내보낼 검사가 없습니다. 기간을 확인하세요 (사람이 확정한 검사만 내보냅니다)")
            target = usb / EXPORT_DIR / f"{date_from:%Y-%m-%d}_{date_to:%Y-%m-%d}"
            result = UsbResult("내보내기")
            files = [(self._image_root / row.rel_path, target / "images" / row.rel_path) for row in rows]
            self._check_space(usb, sum(src.stat().st_size for src, _ in files if src.exists()))
            self._copy_all(files, result, notify)
            if not result.cancelled:
                self._write_manifest(target / MANIFEST_NAME, rows)
            logger.info("USB 내보내기(%s ~ %s): %s", date_from, date_to, result.summary())
            return result
        finally:
            self._busy.release()

    @staticmethod
    def _write_manifest(path: Path, rows: list[ExportRow]) -> None:
        """라벨 목록을 CSV 로 쓴다. (엑셀에서 한글이 깨지지 않도록 BOM 을 붙인다) 임시 파일에 쓴 뒤 이름을 바꾼다."""
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(path.name + PART_SUFFIX)
        with part.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(MANIFEST_HEADER)
            for r in rows:
                writer.writerow((r.inspection_id, r.product_id, r.started_at.astimezone().isoformat(timespec="seconds"),
                                 r.face, r.rel_path, r.human_result, r.defect_type, r.ai_result, r.note))
            f.flush()
            os.fsync(f.fileno())
        os.replace(part, path)

    # ------------------------------------------------------------------ 공통

    def _check_space(self, usb: Path, needed: int) -> None:
        """USB 여유 공간이 필요한 만큼 있는지. (이미 복사된 파일까지 더한 넉넉한 계산이다)"""
        try:
            free = shutil.disk_usage(usb).free
        except OSError as exc:
            raise UsbError(f"USB 용량을 확인하지 못했습니다: {exc}") from exc
        if needed > free:
            raise UsbError(f"USB 공간이 부족합니다 (필요 {needed / 1024**3:.1f} GB, 남음 {free / 1024**3:.1f} GB)")

    def _copy_all(self, files: list[tuple[Path, Path]], result: UsbResult, notify: Progress) -> None:
        """파일 목록을 복사하고 결과를 쌓는다. 취소되거나 연속 실패하면 멈춘다."""
        total = len(files)
        consecutive = 0
        for index, (src, dst) in enumerate(files, start=1):
            if self._cancel.is_set():
                result.cancelled = True
                return
            try:
                if _copy_verified(src, dst):
                    result.copied += 1
                    result.total_bytes += dst.stat().st_size
                else:
                    result.skipped += 1
                consecutive = 0
            except OSError as exc:
                result.failed += 1
                consecutive += 1
                logger.warning("USB 복사 실패 (%s): %s", src, exc)
                if len(result.warnings) < MAX_WARNINGS:
                    result.warnings.append(f"{src.name}: {exc}")
                if consecutive >= MAX_CONSECUTIVE_FAILURES:
                    result.warnings.append("연속으로 실패해서 멈췄습니다. USB 연결을 확인하세요")
                    return
            if index % PROGRESS_EVERY == 0 or index == total:
                notify(f"복사 중 {index}/{total}")
