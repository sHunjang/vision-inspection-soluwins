# 코드 안내서

코드 리뷰 전에 **어떤 파일이 무슨 역할을 하는지** 먼저 파악하기 위한 문서입니다.
코드가 추가될 때마다 함께 갱신합니다. (마지막 갱신: 3-1 이미지 저장)

## 폴더 한눈에 보기

```
vision-inspection/
├─ src/vision_inspection/
│  ├─ config.py                설정 파일을 읽고 검사한다
│  ├─ logging_setup.py         로그 파일과 형식을 설정한다
│  ├─ domain/models.py         검사, 면 이미지, 판정의 데이터 모양
│  └─ storage/                 저장 계층 (이미지, DB, 대기열)
│     └─ sql/
│        ├─ 001_init.sql       표와 규칙을 만든다
│        └─ 002_roles.sql      프로그램 전용 DB 계정과 권한을 만든다
├─ tests/                      각 코드를 검증하는 pytest (test_*.py)
├─ pyproject.toml              pytest 설정 (src 폴더를 import 경로에 추가)
├─ configs/config.example.yaml 설정 예시 (실제 값은 config.local.yaml)
├─ scripts/                    환경 확인 스크립트 (check_env.py, check_gpu.py)
└─ docs/                       문서
```

## 파일별 역할

### `src/vision_inspection/storage/sql/001_init.sql`
- **하는 일**: PostgreSQL에 `inspections`, `images`, `defect_types`, `schema_version` 표를 만든다.
- **핵심 포인트**: 잘못된 값이 못 들어가게 DB 규칙(CHECK, 외래키)을 건다.
- **언제 쓰나**: DB 서버에 처음 설치할 때 1번 실행한다.
- **설계 근거**: `docs/design/db-schema.md`

### `src/vision_inspection/storage/sql/002_roles.sql`
- **하는 일**: 프로그램이 쓸 DB 계정(`vision_app`)을 만들고 최소 권한만 준다.
- **핵심 포인트**: 삭제와 구조 변경은 허용하지 않는다. 비밀번호는 파일에 적지 않고 실행할 때 입력한다.
- **언제 쓰나**: `001_init.sql` 다음에 1번 실행한다.

### `tests/test_db_schema.py`
- **하는 일**: 임시 PostgreSQL을 잠깐 띄워 위 두 SQL을 적용하고, 규칙이 지켜지는지 17개 항목을 확인한 뒤 서버를 끄고 지운다.
- **핵심 포인트**: 운영 DB나 개발 PC에 설치된 기존 PostgreSQL을 건드리지 않는다. PostgreSQL이 없는 PC에서는 자동으로 건너뛴다.
- **실행**: `pytest tests\test_db_schema.py`

### `src/vision_inspection/domain/models.py`
- **하는 일**: 검사 1건(`Inspection`), 면 이미지 1장(`FaceImage`), 판정(`Result`: OK/NG)의 데이터 모양을 정의한다.
- **핵심 포인트**:
  - DB 표(`inspections`, `images`)와 1:1로 대응한다.
  - 잘못된 값은 **만드는 순간** 거부한다: 면 번호 1~5 밖, 절대 경로나 `..` 포함 경로, 빈 제품 ID.
  - `Inspection.confirm()`은 NG일 때 불량 유형이 없으면 거부한다. OK로 바꾸면 유형을 지운다.
  - 다른 모듈을 import하지 않는다. 모든 모듈이 가져다 쓴다.
- **테스트**: `tests/test_domain_models.py`

### `src/vision_inspection/config.py`
- **하는 일**: `config.local.yaml`을 읽어 타입이 있는 설정 객체(`AppConfig`)로 만든다.
- **핵심 포인트**:
  - 항목 누락, 잘못된 타입, 범위 밖 값은 **어느 항목이 문제인지** 한국어로 알리고 `ConfigError`를 낸다.
  - 예시 파일의 빈칸(`여기에_...`)이나 가짜 주소(`.invalid`)가 남아 있으면 거부한다. (카메라는 `rtsp` 모드일 때만)
  - 비밀번호와 카메라 계정은 `repr()`에 나오지 않는다. 실수로 로그에 설정 객체를 찍어도 노출되지 않는다.
- **테스트**: `tests/test_config.py` (예시 파일이 코드와 어긋나지 않는지도 확인)

### `src/vision_inspection/logging_setup.py`
- **하는 일**: 로그를 파일(하루 단위로 나뉘고 30일 보관)과 콘솔에 동시에 남기도록 설정한다.
- **핵심 포인트**: 여러 번 호출해도 같은 로그가 두 번 찍히지 않는다. 로그 폴더가 없으면 만든다.
- **테스트**: `tests/test_logging_setup.py`

### `pyproject.toml`
- pytest가 `src` 폴더를 찾도록 하는 설정. 패키징 설정은 아직 없다.

### `src/vision_inspection/storage/image_store.py`
- **하는 일**: 이미지 1장을 JPEG 파일로 저장하고, DB에 기록할 `FaceImage`(상대 경로 포함)를 돌려준다.
- **핵심 포인트**:
  - **경로 규칙**: `날짜/제품ID/검사ID 앞 8자리/f면번호.jpg`. 검사 ID 폴더 덕분에 재검사해도 덮어쓰지 않는다.
  - **안전한 이름**: 제품 ID에 `\ / : * ? " < > |`가 있거나 `..`, `CON` 같은 Windows 예약 이름이어도 안전한 폴더 이름으로 바꾼다. (바코드 값 때문에 저장이 깨지거나 상위 폴더로 나가는 사고 방지)
  - **안전한 쓰기**: 임시 파일(`.tmp`)에 쓰고 디스크에 반영(`fsync`)한 뒤 이름을 바꾼다. 도중에 전원이 꺼져도 반쪽짜리 이미지가 남지 않는다.
  - **한글 경로**: `cv2.imwrite`는 Windows에서 한글 경로에 실패하므로 `cv2.imencode`로 변환한 뒤 직접 파일에 쓴다.
  - `free_gb()`로 디스크 여유를 확인한다. (화면의 디스크 경고에 사용)
  - 실패하면 `ImageStoreError`를 내고 로그를 남긴다. 카메라와 DB는 모른다.
- **테스트**: `tests/test_image_store.py`

### `src/vision_inspection/storage/__init__.py`
- 저장 계층 패키지 표시 파일. 아직 코드는 없다. 3단계에서 이미지 저장, DB 쓰기, 대기열 코드가 이 폴더에 들어온다.

### `configs/config.example.yaml`
- 설정 항목의 **견본**. 카메라, DB 접속, 저장 경로, USB, 재시도, 경고 기준, 로그가 있다.
- 실제 값은 `configs/config.local.yaml`에 적는다. 이 파일은 Git에 올라가지 않는다.

### `scripts/check_env.py`, `scripts/check_gpu.py`
- 0단계에서 만든 환경 확인용. 각각 패키지 설치 상태, GPU 인식 상태를 출력한다.

## 앞으로 추가될 모듈 (계획, 상세는 `docs/design/modules.md`)

| 모듈 | 역할 | 구현 순서 |
|---|---|---|
| ~~`config.py`, `logging_setup.py`, `domain/`~~ | 설정 읽기, 로그, 데이터 모양 | 3-0 **완료** |
| ~~`storage/image_store.py`~~ | 이미지 파일 저장 | 3-1 **완료** |
| `storage/outbox.py`, `repository.py`, `sender.py` | 대기열, DB 쓰기, 재전송 | 3-2 |
| `camera/` | 샘플 영상 공급원(3-3), RTSP 카메라(3-8), 5대 관리 | 3-3, 3-8 |
| `core/` | 검사 흐름 제어 (화면과 무관) | 3-4 |
| `ui/` | PySide6 화면 (카메라와 DB를 직접 호출하지 않음) | 3-5, 3-6 |
| `storage/usb_export.py` | USB 백업, 운반 | 3-7 |
| `inference/` | ONNX Runtime 추론 | 6단계 |

의존 방향 규칙: `ui → core → camera/storage/inference`, 모든 모듈이 `domain`을 사용.
`ui`는 카메라와 DB를 직접 부르지 않고, `camera`와 `storage`는 서로를 모른다.
