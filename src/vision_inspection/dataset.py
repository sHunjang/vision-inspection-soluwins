"""촬영 폴더들을 학습용 데이터셋 폴더로 정리한다.

결과 구조:  dataset/<제품>/<면>/normal/<촬영시각>.jpg
            dataset/<제품>/<면>/abnormal/<불량유형>/<촬영시각>.jpg
사람이 최종 확인한 결과(OK/NG)를 기준으로 나눈다. 원본 촬영 폴더는 건드리지 않고 복사한다.
"""
from __future__ import annotations

import logging
import shutil
from collections import Counter
from pathlib import Path

from vision_inspection.multi_camera import FACES
from vision_inspection.records import read_record

log = logging.getLogger(__name__)


def build_dataset(capture_dir: Path, dataset_dir: Path) -> Counter:
    """capture_dir 아래 result.json 이 있는 폴더를 dataset_dir 로 복사 정리한다.

    이미 복사된 파일은 건너뛴다(여러 번 실행해도 된다). 폴더별 장수를 Counter 로 돌려준다.
    """
    count: Counter = Counter()
    for rec_path in sorted(capture_dir.glob("*/result.json")):
        folder = rec_path.parent
        rec = read_record(folder)
        # 이름에 쓸 수 없는 문자가 제품명에 있으면 빼 준다.
        product = "".join(ch for ch in rec["product"] if ch not in r'\/:*?"<>|').strip()
        if not product:
            log.warning("제품명이 없어 건너뜀: %s", folder)
            continue
        if rec["human_result"] == "OK":
            subdirs = ["normal"]
        else:
            subdirs = [f"abnormal/{t}" for t in rec["defect_types"]] or ["abnormal/미분류"]
        for face in FACES:
            src = folder / f"{face}.jpg"
            if not src.exists():  # 그 면 카메라가 실패했던 촬영
                continue
            for sub in subdirs:
                dst = dataset_dir / product / face / sub / f"{folder.name}.jpg"
                if dst.exists():
                    continue
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
                count[f"{product}/{face}/{sub}"] += 1
    return count
