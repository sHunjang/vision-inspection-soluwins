# 모듈 구조 설계 (2-4)

> 근거: `docs/design/overview.md`, `db-schema.md`, `ui-wireframe.md`
> 목표: **카메라와 DB 없이도 개발과 테스트가 되는 구조**, 그리고 한 파일이 한 가지 일만 하는 구조

## 1. 폴더 구조

```
src/vision_inspection/
├─ __main__.py            실행 진입점. 부품을 조립해서 시작한다 (python -m vision_inspection)
├─ config.py              설정 파일(yaml)을 읽고 검사해서 설정 객체로 돌려준다
├─ logging_setup.py       로그 파일, 형식, 회전 설정
├─ domain/
│  └─ models.py           검사, 면 이미지, 판정 같은 데이터 모양 (순수 데이터, 다른 모듈을 모름)
├─ camera/
│  ├─ base.py             "프레임 공급원"이 지켜야 할 약속(인터페이스)
│  ├─ file_source.py      샘플 영상/이미지 폴더를 카메라처럼 공급 (개발, 테스트용)
│  ├─ rtsp_source.py      RTSP 카메라 1대: 읽기 스레드, 최신 프레임, 재연결 (3-8)
│  ├─ manager.py          5대를 묶어서 관리, 동시 스냅샷, 오래된 프레임 거부
│  ├─ factory.py          설정(mode)에 맞는 공급원 5개를 만든다
│  └─ sample_media.py     개발용 가짜 PCB 샘플 이미지 생성
├─ storage/
│  ├─ image_store.py      이미지 파일 저장 (경로 규칙, 임시 파일 후 이름 변경)
│  ├─ outbox.py           재전송 대기열 (JSON 파일 쓰기, 읽기, 삭제)
│  ├─ repository.py       PostgreSQL에 쓰기/읽기 (SQL은 이 파일에만)
│  ├─ sender.py           대기열을 DB로 보내는 백그라운드 스레드 (재시도 포함)
│  ├─ usb_export.py       USB 백업(A), 운반(B)
│  └─ sql/                001_init.sql, 002_roles.sql
├─ core/
│  └─ inspection_service.py   검사 흐름 (촬영 → 저장 → 대기열 → 판정 확정). 화면과 무관
├─ inference/             (6단계) ONNX Runtime 추론
│  ├─ base.py             추론기가 지켜야 할 약속
│  └─ onnx_runtime.py
└─ ui/
   ├─ main_window.py      창 틀, 상단 탭, 상태 표시줄
   ├─ inspection_view.py  화면 A (검사)
   ├─ history_view.py     화면 B (이력)
   ├─ status_view.py      화면 C (상태, 설정)
   ├─ bridge.py           core의 콜백을 Qt 신호로 바꿔주는 얇은 연결부
   ├─ theme.py            색과 글자 스타일 (스타일시트를 파이썬 코드로 생성, 한 파일에서 관리)
   ├─ widgets.py          영상 칸, 제품 ID 입력칸, 단축키 버튼 등 작은 부품
   ├─ ports.py            화면이 받는 데이터 모양 (CameraView, StatusInfo)
   └─ main_window.py      창 + 하단 상태 표시줄
```

## 2. 의존 방향 (이 규칙이 구조의 핵심)

```
        ui
        │  (core와 domain만 안다)
        ▼
       core ───────────────┐
        │ (약속으로만 접근)   │
   ┌────┼───────────┐      │
   ▼    ▼           ▼      ▼
 camera storage  inference  domain  ◀── 모두가 쓰는 데이터 모양
```

| 규칙 | 이유 |
|---|---|
| `ui`는 `camera`, `storage`를 **직접 import하지 않는다** | 화면 코드와 카메라/DB 로직이 섞이지 않게 (프로젝트 규칙) |
| `camera`와 `storage`는 **서로를 모른다** | 한쪽을 바꿔도 다른 쪽이 영향받지 않게 |
| `core`는 PySide6를 **import하지 않는다** | 화면 없이 테스트하고, 나중에 화면을 바꿔도 되게 |
| `domain`은 아무것도 import하지 않는다 | 모두가 안전하게 가져다 쓸 수 있게 |
| SQL은 `repository.py`와 `sql/`에만 있다 | DB를 바꿔야 할 때 고칠 곳을 한곳으로 |
| `inference`는 ONNX Runtime만 import한다 | 서버 PC에는 PyTorch가 없다 |

## 3. "약속(인터페이스)"로 연결하기

`core`가 구체적인 카메라 클래스를 직접 쓰지 않고, **"이런 기능이 있는 것"** 이라는 약속만 알게 한다.
비유: 전기 콘센트 규격만 맞으면 어떤 가전도 꽂을 수 있는 것과 같다. 테스트에서는 가짜 부품을 꽂는다.

| 약속 | 기능 | 실제 부품 | 테스트용 가짜 |
|---|---|---|---|
| `FrameSource` | 시작/정지, 최신 프레임 얻기, 상태 | `RtspSource` | `FileSource` |
| `Repository` | 검사 기록 쓰기/읽기 | PostgreSQL 구현 | 메모리에 저장하는 가짜 |
| `Predictor` | 이미지를 받아 판정 | ONNX 구현 | 항상 OK를 내는 가짜 |

파이썬에서는 `typing.Protocol`로 만든다. (상속 없이 "모양만 맞으면 되는" 방식이라 초보자에게도 단순하다.)

## 4. 스레드 구성

| 스레드 | 하는 일 | 주의 |
|---|---|---|
| UI (메인) | 화면 그리기, 키 입력 | **오래 걸리는 일을 하지 않는다** |
| 카메라 읽기 ×5 | 프레임을 계속 읽어 **최신 1장**만 보관 | 한 대의 지연이 다른 대에 영향 없음 |
| 대기열 전송 ×1 | 대기열을 DB로 보냄, 실패 시 재시도 | 검사 흐름을 막지 않음 |
| 촬영/저장 작업 | 촬영 버튼 후 5면 확보와 저장 | UI가 멈추지 않게 별도로 실행 |

### 최신 프레임 보장 (RTSP 지연 대책)
- 프레임에는 **받은 시각**(`time.monotonic()`)을 붙인다.
- 촬영 시점에 "지금부터 `max_frame_age_ms` 이내에 받은 프레임"만 인정한다. 더 오래되면 **오래된 프레임으로 판단하고 촬영 실패**로 처리한다. 지연된 화면을 검사에 쓰는 사고를 막는다.
- 5대의 프레임을 **같은 순간에 가깝게** 가져가기 위해, 읽기 스레드가 아니라 촬영 시점에 한 번에 스냅샷을 뜬다.

### core → ui 통지
- `core`는 PySide6를 모르므로 **일반 콜백**(함수 등록)으로 상태 변화를 알린다.
- `ui/bridge.py`가 콜백을 받아 **Qt 신호**로 바꿔서 화면에 전달한다. (다른 스레드에서 화면을 직접 건드리면 앱이 죽는 문제를 이 한 곳에서 해결)

## 5. 핵심 데이터 모양 (`domain/models.py`)

| 이름 | 내용 |
|---|---|
| `Result` | `OK` / `NG` |
| `FaceImage` | 면 번호, 상대 경로, 촬영 시각 |
| `Inspection` | 검사 ID(UUID), 제품 ID, 시작 시각, 면 이미지 목록, AI 결과/점수, 사람 결과/유형, 확정 시각 |
| `Frame` | 이미지 배열, 받은 시각 (카메라 → core로 전달) |

DB 표(`inspections`, `images`)와 1:1로 대응하게 만들어 변환이 단순하다.

## 6. 설정과 로그

- `config.py`: `config.local.yaml`을 읽어 **타입이 있는 설정 객체**로 만든다. 필수 항목 누락이나 잘못된 값은 시작할 때 한국어 메시지로 알리고 종료한다. (현장에서 반쯤 켜진 상태로 도는 것보다 낫다.)
- `logging_setup.py`: 로그를 `..\vision-logs\`에 날짜별로 회전 저장한다. 카메라, 저장, DB 오류는 반드시 `logging`으로 남긴다.
- 비밀번호가 로그에 찍히지 않도록, 설정 객체를 출력할 때 비밀번호는 가린다.

## 7. 테스트 전략

| 대상 | 방법 |
|---|---|
| `domain`, `config` | 순수 함수 테스트 |
| `image_store`, `outbox` | 임시 폴더(`tmp_path`) |
| `sender` 재시도 | 가짜 `Repository`가 일부러 실패하게 만들어 재시도와 중복 방지 확인 |
| `camera` | `FileSource`와 샘플 영상. 실제 카메라는 현장 확인 |
| `core` | 가짜 `FrameSource`, `Repository`로 촬영→저장→확정 흐름 확인 |
| `repository` | 임시 PostgreSQL (`test_db_schema.py`와 같은 방식) |
| `ui` | 최소한의 실행 확인(창이 뜨는지)과 수동 확인 |

## 8. 3단계 구현 순서와 브랜치

로드맵의 "샘플 영상 → DB → UI → 실제 카메라 → v0.1" 순서를 지키고, 한 번에 하나씩 병합한다.

| 순서 | 내용 | 브랜치 | 구성도 번호 |
|---|---|---|---|
| 3-0 | 설정, 로그, 데이터 모양 | `feature/core-foundation` | 3-A |
| 3-1 | 이미지 저장 (경로 규칙, 안전한 쓰기) | `feature/storage-image` | 3-B |
| 3-2 | 대기열 + DB 쓰기 + 재전송 | `feature/storage-db-outbox` | 3-B |
| 3-3 | 샘플 영상 공급원 + 5대 관리 | `feature/camera-file-source` | 3-D |
| 3-4 | 검사 흐름 (core) | `feature/core-inspection` | 3-A |
| 3-5 | 화면 A 뼈대와 테마 | `feature/ui-inspection` | 3-C |
| 3-6 | 이력, 상태 화면 + 상태 모니터링 | `feature/ui-history-status` | 3-C, 3-E |
| 3-7 | USB 내보내기 | `feature/storage-usb` | 3-B |
| 3-8 | RTSP 실제 카메라 연결 | `feature/camera-rtsp` | 3-D |
| 3-9 | 통합 점검, **v0.1.0 릴리스** | `release/v0.1.0` | |

## 9. 지금 정하지 않고 열어두는 것

| 미정 | 열어두는 방법 |
|---|---|
| 제품 식별 방식 | `product_id`는 문자열. 입력은 `core`가 받는 함수 하나로 한정 |
| 촬영 트리거 | `core.start_inspection()` 호출 한 곳. 키, 센서, 버튼이 모두 이 함수를 부른다 |
| 면별 검사 항목 | 3단계에서는 면별 판정을 하지 않음. 6단계에서 `inference`와 함께 확정 |
| 해상도, 터치 | `theme.py`와 `ui/`에서만 조정 |
