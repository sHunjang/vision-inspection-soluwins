"""현재 활성화된 conda 환경에 필요한 라이브러리가 있는지 확인한다."""
import importlib
import sys

PACKAGES = ["numpy", "cv2", "PySide6", "yaml", "onnxruntime", "onnx", "pytest"]


def main() -> None:
    print(f"Python {sys.version.split()[0]}")
    print(f"실행 파일: {sys.executable}")
    print("-" * 40)
    for name in PACKAGES:
        try:
            module = importlib.import_module(name)
            version = getattr(module, "__version__", "버전 정보 없음")
            print(f"[OK]   {name:12s} {version}")
        except ImportError:
            print(f"[없음] {name:12s}")


if __name__ == "__main__":
    main()