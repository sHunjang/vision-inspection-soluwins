"""설치된 AI 모델 목록을 만든다. (models/<제품>/<면>/model.onnx, threshold.json)"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path

from vision_inspection.judge import model_version
from vision_inspection.multi_camera import FACES

log = logging.getLogger(__name__)


def list_models(models_dir: Path) -> list[dict]:
    """모델 폴더를 훑어 제품, 면, 식별 코드, 임계값, 크기, 수정 시각을 돌려준다.

    임계값 파일이 없으면 threshold 는 None (그 면은 판정에 쓸 수 없다).
    """
    rows: list[dict] = []
    for model in models_dir.glob("*/*/model.onnx"):
        folder = model.parent
        threshold = None
        th = folder / "threshold.json"
        if th.exists():
            try:
                threshold = float(json.loads(th.read_text(encoding="utf-8"))["threshold"])
            except (OSError, ValueError, KeyError):
                log.warning("임계값 파일을 읽지 못함: %s", th)
        rows.append({
            "product": folder.parent.name,
            "face": folder.name,
            "version": model_version(model),
            "threshold": threshold,
            "size_mb": model.stat().st_size / 1e6,
            "modified": datetime.fromtimestamp(model.stat().st_mtime).strftime("%Y-%m-%d %H:%M"),
        })
    order = {f: i for i, f in enumerate(FACES)}
    rows.sort(key=lambda r: (r["product"], order.get(r["face"], 99)))
    return rows
