# 시장 조사: AI 비전 검사 시스템 동향 (2026-12-04 기준)

본 프로젝트에 무엇을 반영할지 정하기 위한 조사 노트입니다.
출처 대부분이 벤더 자료, 포럼, 논문이라서 **수치는 참고용**이며 우리 환경에서 직접 측정해 확인합니다.

## 1. 요약

| 주제 | 시장 흐름 | 본 프로젝트 반영 |
|---|---|---|
| 추론 위치 | 클라우드가 아니라 **현장(엣지)에서 실시간 추론**이 기본 | 서버 PC에서 CPU 추론 (이미 설계됨) |
| 모델 방식 | 불량 샘플이 적은 현장은 **이상 탐지**(정상만 학습)가 많이 쓰임 | Anomalib 사용 (이미 설계됨) |
| 배포 형식 | ONNX / OpenVINO로 내보내 CPU에서 구동 | ONNX Runtime 우선, 느리면 OpenVINO 검토 |
| 사람 확인 | AI는 속도와 일관성, 사람은 애매한 경우의 판단을 맡는 **Human-in-the-loop** | 사람 최종 확인 결과를 라벨로 저장해 재학습에 사용 |
| 오탐 관리 | 과검(정상을 불량으로 판정), 미검(불량을 정상으로 판정)을 **따로 측정** | 판정 로그에 AI 결과와 사람 결과를 둘 다 저장 |
| 카메라 입력 | RTSP는 **버퍼 지연**이 흔함. 스레드로 최신 프레임만 유지하는 패턴이 표준 | 카메라별 리더 스레드 + 최신 프레임 1장 유지 |
| 3D 비전 | 납땜 높이, 들뜸 같은 항목은 2D로 한계가 있어 3D 추가 추세 | 1차 범위 밖. 한계로 문서에 기록 |

## 2. 항목별 상세

### 2-1. 엣지 추론과 모델
- 현장 PC나 임베디드 장치에서 AI 판정을 돌려 실시간성을 확보하는 구성이 일반적입니다.
- Anomalib은 ONNX, OpenVINO, Torch 형식으로 내보내기를 지원합니다. OpenVINO 추론기는 CPU를 장치로 지정할 수 있습니다.
- Anomalib ONNX 내보내기에는 제약이 있습니다. 안티앨리어싱을 끄고 CenterCrop을 대체하는 처리가 들어갑니다. **변환 후 개발 PC와 서버 PC의 결과가 일치하는지 검증**해야 합니다 (5-B단계).
- 확인하지 못한 것: EfficientAD, PatchCore의 CPU 속도 실측값. 5단계에서 직접 측정합니다.

### 2-2. Human-in-the-loop
- 사람의 확정, 오탐 기각, 라벨 수정을 개선 루프로 되돌리는 구성이 권장됩니다.
- 논문(DVQI)은 현장 피드백 학습으로 정확도 97.8%, 과검 1.7%, 미검 3.7%를 보고했습니다. 우리 목표값을 정할 때 참고만 합니다.
- 능동 학습: 모델이 불확실한 샘플만 사람에게 물어 라벨링 수고를 줄이는 방식입니다. 8단계(재학습)에서 검토합니다.

### 2-3. RTSP 최신 프레임
- 문제: OpenCV의 FFmpeg 백엔드가 프레임을 쌓아두어 **몇 초 전 화면**이 읽힐 수 있습니다.
- 표준 해법: 카메라마다 읽기 스레드를 두고, 계속 프레임을 비우면서 가장 최신 1장만 보관합니다. 검사 시점에 그 1장을 가져갑니다.
- 보조 옵션: RTSP를 TCP로, `fflags=nobuffer`, `flags=low_delay`. 포럼 보고로는 지연이 1.5초에서 0.1초로 줄었습니다. 단 Windows에서 환경변수 방식이 안 먹었다는 보고도 있으므로 **우리 PC에서 실측**합니다.
- 카메라별 독립 스레드는 "한 대가 끊겨도 나머지는 동작"하는 요구와도 맞습니다.

### 2-4. 3D 비전
- 납땜 형상, 리드 들뜸, 휨은 위에서 찍은 2D 영상으로 안정적으로 잡기 어렵다는 지적이 있습니다.
- 1차 버전은 2D 5면 촬영으로 진행하고, 납땜 항목은 한계가 있을 수 있음을 요구사항에 명시합니다.

## 3. 본 프로젝트에 반영하는 결정

1. 카메라 수집은 **카메라당 스레드 + 최신 프레임 1장** 구조로 설계한다.
2. 판정 기록에는 `AI 판정`, `AI 점수`, `사람 판정`, `불량 유형`을 **별도 컬럼**으로 둔다 (과검/미검 분석용).
3. 이미지 원본은 판정 전에 먼저 저장한다 (AI가 실패해도 데이터는 남도록).
4. ONNX 변환 후 개발 PC와 서버 PC의 결과 일치 검증을 5단계 완료 조건에 넣는다.
5. 3D 검사는 범위 밖으로 두되 한계로 기록한다.

## 4. 출처

- [AI-Powered AOI Inspection (Advantech 사례, 벤더 자료)](https://www.advantech.com/en/resources/case-study/ai-powered-aoi-inspection-improves-manufacturing-quality)
- [AI in PCB manufacturing (Tribune India, 협찬 기사)](https://www.tribuneindia.com/partner-exclusives/ai-in-pcb-manufacturing-role-in-detecting-defects-during-production/)
- [PCB 검사 논문 (Politecnico di Milano, 2026)](https://www.politesi.polimi.it/retrieve/13c23d19-e269-4c77-a114-38b1478b0a92/2026_03_Griffanti.pdf)
- [Anomalib 내보내기 문서 v2.2.0](https://anomalib.readthedocs.io/en/v2.2.0/markdown/guides/reference/deploy/index.html)
- [Anomalib 2.3.0 (PyPI)](https://pypi.org/project/anomalib/2.3.0/)
- [DVQI: 전자제품 자동 외관 검사 시스템 (arXiv)](https://arxiv.org/pdf/2312.09232)
- [Human in the AI loop via xAI and Active Learning (arXiv)](https://arxiv.org/pdf/2307.05508)
- [Quality Digest: 전문가 검토 중심 검사 (벤더 기고)](https://www.qualitydigest.com/node/38926/)
- [OpenCV 포럼: RTSP 지연](https://forum.opencv.org/t/latency-in-rtsp-link/18201)
- [Roboflow: RTSP 스트림 처리](https://blog.roboflow.com/process-rtsp-streams/)
