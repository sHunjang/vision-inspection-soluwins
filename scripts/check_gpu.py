"""PyTorch가 GPU(RTX 5060)를 실제로 사용할 수 있는지 확인한다."""
import time

import torch


def main() -> None:
    print(f"PyTorch 버전      : {torch.__version__}")
    print(f"빌드 CUDA 버전    : {torch.version.cuda}")
    print(f"GPU 사용 가능     : {torch.cuda.is_available()}")

    if not torch.cuda.is_available():
        print("[실패] GPU를 인식하지 못했습니다. CUDA 12.8 이상 빌드가 맞는지 확인하세요.")
        return

    print(f"GPU 이름          : {torch.cuda.get_device_name(0)}")
    print(f"GPU 연산 능력     : {torch.cuda.get_device_capability(0)}")
    print(f"지원 아키텍처     : {torch.cuda.get_arch_list()}")

    # 실제 연산이 되는지 확인 (인식만 되고 연산에서 죽는 경우를 잡기 위함)
    a = torch.randn(4096, 4096, device="cuda")
    b = torch.randn(4096, 4096, device="cuda")
    torch.cuda.synchronize()
    start = time.time()
    for _ in range(10):
        c = a @ b
    torch.cuda.synchronize()
    print(f"행렬 연산 10회    : {time.time() - start:.3f}초")
    print(f"결과 형태/장치    : {tuple(c.shape)} / {c.device}")
    print("[성공] GPU 연산이 정상 동작합니다.")


if __name__ == "__main__":
    main()