"""여러 테스트가 함께 쓰는 준비물(fixture).

pg: 임시 폴더에 별도 PostgreSQL 을 잠깐 띄우고 스키마를 적용한다. 기존에 설치된 PostgreSQL 은 건드리지 않는다.
    PostgreSQL 실행 파일(initdb 등)을 찾지 못하면 이 fixture 를 쓰는 테스트는 건너뛴다.
"""

from __future__ import annotations

import glob
import shutil
import socket
import subprocess
from pathlib import Path

import pytest

SQL_DIR = Path(__file__).resolve().parents[1] / "src" / "vision_inspection" / "storage" / "sql"
APP_USER = "vision_app"
APP_PASSWORD = "test-only-password"


def _find_pg_bin() -> Path | None:
    """PostgreSQL 실행 파일 폴더를 찾는다. PATH, 기본 설치 위치 순서."""
    found = shutil.which("initdb")
    if found:
        return Path(found).parent
    candidates = sorted(glob.glob(r"C:\Program Files\PostgreSQL\*\bin\initdb.exe"), reverse=True)
    return Path(candidates[0]).parent if candidates else None


def _free_port() -> int:
    """비어 있는 포트 번호를 하나 얻는다."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="session")
def pg(tmp_path_factory):
    """임시 PostgreSQL 을 띄우고 스키마를 적용한 뒤 접속 정보를 돌려준다. 끝나면 종료하고 지운다."""
    bin_dir = _find_pg_bin()
    if bin_dir is None:
        pytest.skip("PostgreSQL 실행 파일을 찾을 수 없어 건너뜁니다")

    data_dir = tmp_path_factory.mktemp("pgdata")
    port = _free_port()

    def exe(name: str) -> str:
        """실행 파일 이름으로 전체 경로를 만든다."""
        return str(bin_dir / name)

    subprocess.run(
        [exe("initdb"), "-D", str(data_dir), "-U", "postgres", "-A", "trust", "-E", "UTF8"],
        check=True, capture_output=True,
    )
    # 주의: 서버 프로세스가 출력 파이프를 계속 붙잡아 테스트가 멈추므로 capture_output 대신 DEVNULL을 쓴다
    subprocess.run(
        [exe("pg_ctl"), "start", "-D", str(data_dir), "-w", "-o", f"-p {port} -c listen_addresses=127.0.0.1",
         "-l", str(data_dir / "server.log")],
        check=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        def psql(*args: str) -> None:
            subprocess.run(
                [exe("psql"), "-h", "127.0.0.1", "-p", str(port), "-U", "postgres", "-v", "ON_ERROR_STOP=1", *args],
                check=True, capture_output=True,
            )

        psql("-d", "postgres", "-c", "CREATE DATABASE vision")
        psql("-d", "vision", "-f", str(SQL_DIR / "001_init.sql"))
        psql("-d", "vision", "-v", f"app_password='{APP_PASSWORD}'", "-f", str(SQL_DIR / "002_roles.sql"))
        yield {"host": "127.0.0.1", "port": port, "dbname": "vision"}
    finally:
        subprocess.run([exe("pg_ctl"), "stop", "-D", str(data_dir), "-m", "immediate"], capture_output=True, check=False)
