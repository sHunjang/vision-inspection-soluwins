r"""5단계: 이상 탐지(Anomalib Padim) 학습 → ONNX 변환 → 우리 추론 모듈로 검증 → 프로그램이 읽는 모델 폴더 만들기.

사용법 (PowerShell, vision-dev 활성화 후):
    python scripts\train_anomaly.py --dataset ..\vision-data\dataset-v1 --out ..\vision-models\v1 --version v1
    python scripts\train_anomaly.py --dataset ... --out ... --version v1 --faces 1 2

--dataset 은 scripts\prepare_dataset.py 의 출력 폴더다. (faceN\normal, normal_test, abnormal\<불량유형>)
결과: <out>\faceN\model.onnx + model.json  (프로그램의 ai.model_dir 에 <out> 을 적는다)

모델 약속(docs/data-collection.md): 입력 [1,3,H,W] 0~1 RGB(정규화는 모델 안에 포함 → mean 0, std 1),
출력 0번 pred_score 는 0~1 로 보정된 점수이고 기준(threshold) 0.5 가 Anomalib 의 기본이다.
학습용 정상 사진은 면마다 50장 이상을 권장한다. (임시 기준)
"""

from __future__ import annotations

import argparse
import json
import logging
import shutil
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

logger = logging.getLogger("train_anomaly")

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp"}
INPUT_SIZE = 256  # Anomalib Padim 기본 입력 크기 (가로세로 비율은 무시하고 정사각형으로 맞춘다)
THRESHOLD = 0.5  # Anomalib 이 보정한 점수의 기본 기준
SCORE_OUTPUT = 0  # pred_score


def list_images(folder: Path) -> list[Path]:
    """폴더(하위 폴더 포함)의 이미지 파일을 이름순으로 돌려준다. 폴더가 없으면 빈 목록."""
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.rglob("*") if p.suffix.lower() in IMAGE_EXTENSIONS)


def stage_face(face_dir: Path, staging: Path) -> dict[str, int]:
    """Anomalib 은 한글 경로를 거부하므로, 이미지를 영문 이름의 임시 폴더로 복사한다. (불량 유형 이름은 학습에 필요 없다)

    staging\\normal, normal_test, abnormal 을 만들고 폴더별 장수를 돌려준다.
    """
    counts: dict[str, int] = {}
    for sub in ("normal", "normal_test", "abnormal"):
        target = staging / sub
        target.mkdir(parents=True, exist_ok=True)
        images = list_images(face_dir / sub)
        for index, image in enumerate(images):
            shutil.copy2(image, target / f"{index:05d}{image.suffix.lower()}")
        counts[sub] = len(images)
    return counts


def inline_weights(onnx_path: Path) -> None:
    """ONNX 가중치가 옆 파일(model.onnx.data)로 나뉘어 있으면 model.onnx 하나로 합친다. (배포 때 파일 하나만 옮기도록)"""
    import onnx

    model = onnx.load(str(onnx_path), load_external_data=True)
    onnx.save(model, str(onnx_path), save_as_external_data=False)
    data_file = onnx_path.with_name(onnx_path.name + ".data")
    if data_file.exists():
        data_file.unlink()


def write_model_json(folder: Path, version: str) -> Path:
    """프로그램이 읽는 model.json 을 쓴다."""
    meta = {
        "version": version,
        "threshold": THRESHOLD,
        "input_size": [INPUT_SIZE, INPUT_SIZE],
        "mean": [0.0, 0.0, 0.0],
        "std": [1.0, 1.0, 1.0],
        "score_output": SCORE_OUTPUT,
    }
    path = folder / "model.json"
    path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def read_image(path: Path) -> np.ndarray:
    """한글 경로도 읽을 수 있게 바이트로 읽어 디코딩한다."""
    image = cv2.imdecode(np.fromfile(str(path), np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError(f"이미지를 읽을 수 없습니다: {path}")
    return image


def verify_face(model_root: Path, face: int, face_dir: Path) -> dict[str, float | int]:
    """만든 모델을 프로그램과 같은 추론 모듈로 읽어, 시험용 정상과 불량의 점수를 비교한다.

    점수는 기준으로 나눈 값이다. (1.0 이상이면 불량 판정)
    """
    from vision_inspection.inference.loader import load_inferencer

    inferencer = load_inferencer(model_root)

    def scores(folder: Path) -> list[float]:
        """폴더의 이미지마다 점수를 구한다."""
        return [inferencer.predict({face: read_image(p)}).score for p in list_images(folder)]

    normal, abnormal = scores(face_dir / "normal_test"), scores(face_dir / "abnormal")
    report: dict[str, float | int] = {
        "normal_test_count": len(normal),
        "abnormal_count": len(abnormal),
        "normal_false_alarms": sum(s >= 1.0 for s in normal),
        "abnormal_missed": sum(s < 1.0 for s in abnormal),
    }
    if normal:
        report["normal_max_score"] = round(max(normal), 3)
    if abnormal:
        report["abnormal_min_score"] = round(min(abnormal), 3)
    return report


def train_face(face: int, face_dir: Path, model_root: Path, version: str, work: Path) -> dict[str, float | int]:
    """면 1개를 학습하고 ONNX 로 내보내 model_root\\faceN 에 놓은 뒤 검증 결과를 돌려준다."""
    from anomalib.data import Folder
    from anomalib.deploy import ExportType
    from anomalib.engine import Engine
    from anomalib.models import Padim

    staging = work / f"stage{face}"
    counts = stage_face(face_dir, staging)
    if counts["normal"] == 0:
        raise ValueError(f"면 {face}: 학습용 정상 이미지(normal)가 없습니다")
    if counts["normal"] < 50:
        logger.warning("면 %d: 학습용 정상이 %d장입니다. 50장 이상을 권장합니다 (임시 기준)", face, counts["normal"])
    has_test = counts["abnormal"] > 0 and counts["normal_test"] > 0
    if not has_test:
        logger.warning("면 %d: 시험용 정상 또는 불량이 없어 성능을 평가할 수 없습니다", face)

    datamodule = Folder(
        name=f"face{face}",
        root=staging,
        normal_dir="normal",
        abnormal_dir="abnormal" if counts["abnormal"] else None,
        normal_test_dir="normal_test" if counts["normal_test"] else None,
        train_batch_size=8,
        eval_batch_size=8,
        num_workers=0,  # Windows 에서는 0 이 안전하다
    )
    model = Padim(backbone="resnet18")
    engine = Engine(default_root_dir=str(work / f"run{face}"), accelerator="auto", devices=1, logger=False)
    engine.fit(model=model, datamodule=datamodule)
    exported = Path(engine.export(model=model, export_type=ExportType.ONNX, export_root=str(work / f"export{face}")))

    target = model_root / f"face{face}"
    target.mkdir(parents=True, exist_ok=True)
    shutil.copy2(exported, target / "model.onnx")
    data_file = exported.with_name(exported.name + ".data")
    if data_file.exists():
        shutil.copy2(data_file, target / data_file.name)
    inline_weights(target / "model.onnx")
    write_model_json(target, version)
    return verify_face(model_root, face, face_dir) if has_test else {}


def main() -> int:
    """면별로 학습하고 결과를 출력한다. 모두 성공하면 0."""
    parser = argparse.ArgumentParser(description="이상 탐지 모델 학습과 ONNX 변환")
    parser.add_argument("--dataset", type=Path, required=True, help="prepare_dataset.py 의 출력 폴더")
    parser.add_argument("--out", type=Path, required=True, help="모델을 저장할 새 폴더 (ai.model_dir 에 적는다)")
    parser.add_argument("--version", required=True, help="모델 버전 이름 (예: v1)")
    parser.add_argument("--faces", type=int, nargs="*", default=[1, 2, 3, 4, 5], help="학습할 면 번호 (기본: 모두)")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    if args.out.exists() and any(args.out.iterdir()):
        print(f"출력 폴더가 비어 있지 않습니다. 새 폴더를 지정하세요: {args.out}")
        return 2
    faces = [f for f in args.faces if (args.dataset / f"face{f}" / "normal").is_dir()]
    if not faces:
        print(f"학습할 면이 없습니다. faceN\\normal 폴더가 있는지 확인하세요: {args.dataset}")
        return 2

    failed = 0
    with tempfile.TemporaryDirectory(prefix="vi_train_") as tmp:
        work = Path(tmp)
        if not str(work).isascii():
            print(f"임시 폴더 경로에 한글이 있어 학습할 수 없습니다: {work}")
            return 2
        for face in faces:
            print(f"===== 면 {face} 학습 =====")
            try:
                report = train_face(face, args.dataset / f"face{face}", args.out, args.version, work)
            except Exception:
                logger.exception("면 %d 학습 실패", face)
                failed += 1
                continue
            print(f"면 {face} 검증: {report if report else '평가 데이터 없음'}")
    print("완료" if not failed else f"실패한 면: {failed}개")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
