"""정상 사진으로 이상 탐지 모델을 학습하고 ONNX 로 내보낸다. (개발 PC 전용: PyTorch/Anomalib 필요)

이 파일은 현장 PC 에서 가져오면 안 된다. 현장 PC 쪽은 ONNX Runtime 만 쓴다.
"""
from __future__ import annotations

import logging
import shutil
import tempfile
from pathlib import Path

log = logging.getLogger(__name__)


def train_one(normal_dir: Path, out_dir: Path, max_images: int | None = None) -> Path:
    """normal_dir 의 정상 사진으로 Padim 모델을 학습해 out_dir/model.onnx 를 만든다.

    Anomalib 은 한글 경로를 못 읽으므로, 사진을 영문 임시 폴더로 복사해서 학습한다.
    """
    import onnx
    from anomalib.data import Folder
    from anomalib.engine import Engine
    from anomalib.models import Padim
    from anomalib.post_processing import PostProcessor

    images = sorted(normal_dir.glob("*.jpg"))[:max_images]
    if len(images) < 3:
        raise ValueError(f"정상 사진이 너무 적습니다 ({len(images)}장): {normal_dir}")
    out_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="vi_train_") as tmp:
        stage = Path(tmp) / "normal"
        stage.mkdir()
        for i, img in enumerate(images):
            shutil.copy2(img, stage / f"{i:05d}.jpg")
        log.info("학습 시작: 정상 %d장", len(images))

        data = Folder(
            name="one", root=tmp, normal_dir="normal",
            train_batch_size=8, eval_batch_size=8, num_workers=0,
        )
        # 점수를 0~1 로 바꾸는 자동 보정은 끈다. 정상 사진만으로는 보정이 엉터리가 되어
        # 모든 점수가 1.0 이 되기 때문이다. 원래 점수를 내고, 임계값은 우리가 직접 정한다.
        model = Padim(post_processor=PostProcessor(
            enable_normalization=False, enable_thresholding=False,
            enable_threshold_matching=False))
        engine = Engine(default_root_dir=str(Path(tmp) / "work"), logger=False)
        engine.fit(model=model, datamodule=data)
        exported = engine.export(model=model, export_type="onnx",
                                 export_root=str(Path(tmp) / "export"), model_file_name="model")
        onnx_files = list(Path(tmp, "export").rglob("*.onnx")) if exported is None else [exported]
        if not onnx_files:
            raise RuntimeError("ONNX 파일이 만들어지지 않았습니다")
        dst = out_dir / "model.onnx"
        # 내보내기가 가중치를 model.onnx.data 로 따로 빼 둘 수 있어서, 하나의 파일로 합쳐 저장한다.
        onnx.save_model(onnx.load(str(onnx_files[0])), str(dst), save_as_external_data=False)
    log.info("모델 저장: %s", dst)
    return dst
