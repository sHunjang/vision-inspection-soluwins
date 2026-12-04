# vision-inspection

PCB 제품 외관 양불 검사 프로그램. 카메라 5대(IP 또는 USB)로 제품 5면을 촬영하고, 사람이 OK/NG 를 확정하며, 이미지는 검사 PC 디스크에, 기록은 사내 PostgreSQL 에 남깁니다. 이 데이터로 이후 AI 판정(이상 탐지)을 학습합니다.

## 상태
- 버전: **v0.1.0 (수집 프로그램)**. 현장 투입 전 점검이 필요합니다 → [현장 투입 점검표](docs/field-checklist.md)
- 완료: 환경, 요구사항, 설계, 수집 프로그램(촬영, 저장, DB 기록과 재전송, 이력, 상태, USB 백업과 내보내기, RTSP/USB 카메라)
- 다음: 현장 데이터 수집(4단계) → AI 모델(5단계)
- 진행 현황: [docs/progress.md](docs/progress.md)

## 실행

```powershell
conda activate vision-dev          # 개발. 서버 PC 는 vision-run
copy configs\config.example.yaml configs\config.local.yaml   # 실제 값을 채운다 (Git 에 올리지 않음)
python -m vision_inspection
```

카메라 없이 해 보려면 샘플 영상을 만들어 `camera.mode: "file"` 로 쓴다: `python scripts\make_sample_media.py D:\vision-data\samples`

점검 도구: `python scripts\check_cameras.py` (카메라 5대 확인, `--scan-usb` 로 USB 장치 번호 찾기)
### 실행 파일(exe)로 만들기

```powershell
python scripts\build_exe.py                  # dist\vision-inspection\vision-inspection.exe 생성 (폴더째 복사해서 쓴다)
dist\vision-inspection\vision-inspection.exe --selftest   # 라이브러리 점검 후 3초 뒤 스스로 종료
```

exe 는 자기 폴더의 `configs\config.local.yaml` 을 읽는다. 예시 파일(`config.example.yaml`)이 함께 복사된다.

검사 PC 설치, 자동 실행, 되돌리기: `docs/deploy.md`

## 개발

- 테스트: `pytest` / 코드 검사: `ruff check src tests`
- 화면은 offscreen 모드로, DB 는 임시 PostgreSQL 로 테스트한다 (PostgreSQL 이 설치되어 있어야 DB 테스트가 실행됨)

## 문서
- [개발 규칙](docs/dev-rules.md)
- [배포와 되돌리기](docs/deploy.md)
- [현장 투입 점검표](docs/field-checklist.md)
- [4단계 데이터 수집과 정제 안내](docs/data-collection.md)
- [코드 안내(파일별 역할)](docs/code-guide.md)
- [진행 현황](docs/progress.md)
- [요구사항](docs/requirements.md) · [시장 조사](docs/market-research.md)
- 설계: [개요](docs/design/overview.md) · [DB](docs/design/db-schema.md) · [화면](docs/design/ui-wireframe.md) · [모듈](docs/design/modules.md)
