"""로그 설정 시험."""
import logging

from vision_inspection.logs import setup_logging


def test_writes_to_file_without_duplicates(tmp_path):
    setup_logging(tmp_path / "logs")
    path = setup_logging(tmp_path / "logs")  # 두 번 불러도
    logging.getLogger("x").error("카메라 오류 시험")
    for h in logging.getLogger().handlers:
        h.flush()
    text = path.read_text(encoding="utf-8")
    assert text.count("카메라 오류 시험") == 1
    setup_logging(None)  # 다른 테스트에 영향이 없게 되돌린다
