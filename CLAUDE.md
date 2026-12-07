# vision-inspection

PCB 제품의 외관 검사 프로그램. IP 카메라 5대로 제품 5면을 촬영하고, AI가 판정한 뒤 사람이 최종 확인한다.

## 프로젝트 개요

- 검사 대상: PCB 제품 (스티커 부착 여부와 위치, 납땜 상태, 나사 유무 등. 정확한 항목은 `docs/requirements.md` 참고)
- 구성: 카메라 5대(IP 카메라 RTSP 또는 USB) → 수집 프로그램(PySide6 GUI) → 이미지 저장 + PostgreSQL 기록(사내 별도 서버) → AI 판정 → 사람 최종 확인
- 개발 순서: 먼저 "수집 프로그램"을 만들어 현장에서 데이터를 모으고, 그 데이터로 AI 모델을 학습한다.
- AI 방식: 이상 탐지(Anomalib) 학습 → ONNX 변환 → 서버 PC에서 ONNX Runtime(CPU)으로 추론
- 개발 PC: Windows, NVIDIA RTX 5060 (PyTorch는 CUDA 12.8 이상 빌드 필요)
- 서버 PC(배포 대상): GPU 없음을 전제로 한다. 인터넷 연결 여부는 미정이므로 오프라인 설치도 가능해야 한다.

## 사용자와 작업 방식 (가장 중요)

사용자는 **혼자 진행하는 초보 개발자**이며, 이 프로젝트로 개발 흐름 전체(Git Flow, 환경 분리, 테스트, 배포)를 배우는 것도 목적이다.

- 항상 **한국어**로 답한다. 격식 있되 부드러운 존댓말을 쓴다.
- 한 번에 큰 작업을 하지 않는다. **작게 동작하는 것 → 점진적 개선**으로 진행한다.
- 작업 하나(과제)마다 다음 순서로 안내한다: 목표와 이유 → 개념 → 실행 순서 → 코드/명령어 → 확인 방법 → 자주 나는 오류 → 이해 점검 질문
- 새 개념이 나오면 초보자 눈높이로 한두 줄 먼저 설명한다. 어려운 용어는 쉬운 비유와 함께 쓴다.
- 코드를 작성하거나 수정하면 **무엇을 왜 바꿨는지** 짧게 설명한다.
- 사용자가 `/10x`, `/brutal`, `/steps` 같은 슬래시 명령을 쓰면 명령어 이름을 설명하지 말고 바로 그 방식대로 답한다.
- 불확실한 요구사항은 추측으로 진행하지 말고 먼저 묻는다. 질문은 꼭 필요한 것만, 최대 3개로 한다.

## 환경과 명령어

- 셸은 **Windows PowerShell**이다. bash 문법(`export`, `&&`, `rm -rf`, `ls -la`)을 쓰지 않는다.
- 폴더/파일 생성 명령어가 필요하면 PowerShell(`New-Item` 등)로 함께 제시한다.
- conda 환경은 두 개다. 정의는 `environment.dev.yml`, `environment.runtime.yml`.
  - `vision-dev`: 개발, 테스트, 변환용 (기본으로 사용)
  - `vision-run`: 서버 PC 배포용 최소 구성 (PyTorch 없음, ONNX Runtime만)
- 코드를 실행하기 전에 `vision-dev`가 활성화되어 있는지 확인한다.
- 새 라이브러리를 추가할 때는 어느 환경에 필요한지(dev만 / run도) 먼저 판단하고, 해당 `environment.*.yml`도 함께 수정한다.
- PyTorch 설치(5단계 이후): `pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128`
- 환경 확인: `python scripts\check_env.py`, GPU 확인: `python scripts\check_gpu.py`

## 폴더 구조

```
vision-inspection/
├─ src/vision_inspection/   프로그램 코드
├─ configs/                 설정 예시 파일 (config.example.yaml)
├─ tests/                   테스트 코드 (pytest)
├─ docs/                    문서 (요구사항, 개발 규칙 등)
└─ scripts/                 보조 스크립트
```

- 이미지, 모델, 로그는 **저장소 밖**에 둔다: `..\vision-data\`, `..\vision-models\`, `..\vision-logs\`
- 이 경로는 코드에 하드코딩하지 않고 설정 파일(yaml)에서 읽는다.

## Git 규칙

@docs/dev-rules.md

위 문서가 기준이다. 추가로 Claude Code는 다음을 지킨다.

- **main과 develop에는 직접 커밋하지 않는다.** 항상 `feature/*` 브랜치에서 작업한다.
- 작업을 시작할 때 현재 브랜치를 `git branch --show-current`로 확인한다.
- `git push`, `git merge`, 브랜치 삭제는 **사용자에게 명령어를 보여주고 확인받은 뒤** 실행한다. 학습 목적상 사용자가 직접 입력하게 해도 좋다.
- 다음 명령은 사용자의 명시적 요청 없이는 절대 쓰지 않는다: `git push --force`, `git reset --hard`, `git clean -fd`, `git rebase`(히스토리 변경), `git commit --amend`(이미 push한 커밋)
- 커밋 메시지: `타입: 한 줄 설명` (한글, 50자 이내). 타입은 feat, fix, docs, test, refactor, chore.
- 커밋 전에 `git status`로 올라갈 파일을 확인하고, 이미지, 모델, DB, 로그, `*.local.yaml`, 비밀번호가 섞여 있으면 중단하고 알린다.

## 코드 작성 규칙

- Python 3.11, 타입 힌트를 쓴다. 경로는 `pathlib.Path`를 쓴다.
- 함수와 클래스에는 한국어 docstring을 간단히 붙인다.
- `print` 대신 `logging`을 쓴다 (카메라, 저장, DB 오류는 반드시 로그를 남긴다).
- 카메라 계정, 비밀번호, IP는 코드에 쓰지 않는다. `configs/config.local.yaml`에서 읽는다 (이 파일은 Git에 올리지 않는다).
- 한 파일, 한 함수는 하나의 일만 한다. UI 코드와 카메라/DB 로직을 섞지 않는다.
- 새 기능에는 가능한 한 pytest 테스트를 함께 만든다. 카메라 없이도 테스트할 수 있게 샘플 이미지/영상을 쓴다.
- 코드 검사: `ruff check src tests`, 테스트: `pytest`
- 요청받지 않은 리팩터링, 폴더 구조 변경, 라이브러리 교체는 하지 않는다. 필요해 보이면 제안만 한다.

## 개발 로드맵과 현재 위치

| 단계 | 내용 | 상태 |
|---|---|---|
| 0 | 환경 세팅 (Git Flow, conda, GPU 확인) | 완료 (v0.0.1) |
| 1 | 요구사항 정리 (`docs/requirements.md`) | 초안 완료 (현장 질문 대기) |
| 2 | 분석과 설계 (DB, 화면, 모듈 구조) | 완료 (`docs/design/`) |
| 3 | 수집 프로그램 (샘플 영상 → DB → UI → 실제 카메라 → v0.1) | 구현 완료, 현장 점검 대기 (v0.1.0 후보, `docs/field-checklist.md`) |
| 4 | 현장 데이터 수집과 정제 | 예정 |
| 5 | AI 모델 PoC, ONNX 변환, CPU 검증 | 진행 중 (학습→변환→검증 스크립트 완성, 합성 데이터로 확인. 실제 데이터 대기) |
| 6 | 통합과 테스트 | 예정 |
| 7 | 배포 (오프라인 설치, 자동 실행, 롤백) | 준비 완료 (exe 빌드, 배포 zip, `install.ps1`, `docs/deploy.md`). 깨끗한 PC 확인 대기 |
| 8 | 운영과 유지보수 (재학습 순환) | 예정 |

현재 단계가 바뀌면 이 표의 상태를 갱신한다.

## 알아둘 기술 주의점

- RTSP 카메라는 프레임이 버퍼에 쌓여 **지연된 화면**을 읽기 쉽다. 검사용 촬영은 항상 "최신 프레임"을 얻도록 설계한다.
- 카메라 5대는 한 대가 끊겨도 나머지가 동작하도록 예외 처리와 재연결을 고려한다.
- 서버 PC에는 PyTorch를 설치하지 않는다. 추론 코드는 ONNX Runtime만 쓰도록 분리한다.
- 모델 파일, 이미지, 로그, DB 파일은 Git에 올리지 않는다 (`.gitignore` 참고).