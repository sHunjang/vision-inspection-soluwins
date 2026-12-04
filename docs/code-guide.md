# 코드 안내서

코드 리뷰 전에 **어떤 파일이 무슨 역할을 하는지** 먼저 파악하기 위한 문서입니다.
코드가 추가될 때마다 함께 갱신합니다. (마지막 갱신: 2-2 DB 스키마)

## 폴더 한눈에 보기

```
vision-inspection/
├─ src/vision_inspection/
│  └─ storage/                 저장 계층 (이미지, DB, 대기열)
│     └─ sql/
│        ├─ 001_init.sql       표와 규칙을 만든다
│        └─ 002_roles.sql      프로그램 전용 DB 계정과 권한을 만든다
├─ tests/
│  └─ test_db_schema.py        위 SQL이 의도대로 동작하는지 검증한다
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

### `src/vision_inspection/storage/__init__.py`
- 저장 계층 패키지 표시 파일. 아직 코드는 없다. 3단계에서 이미지 저장, DB 쓰기, 대기열 코드가 이 폴더에 들어온다.

### `configs/config.example.yaml`
- 설정 항목의 **견본**. DB 접속, 저장 경로, USB, 재시도, 경고 기준이 있다.
- 실제 값은 `configs/config.local.yaml`에 적는다. 이 파일은 Git에 올라가지 않는다.

### `scripts/check_env.py`, `scripts/check_gpu.py`
- 0단계에서 만든 환경 확인용. 각각 패키지 설치 상태, GPU 인식 상태를 출력한다.

## 앞으로 추가될 모듈 (계획, 상세는 `docs/design/modules.md`)

| 모듈 | 역할 | 구현 순서 |
|---|---|---|
| `config.py`, `logging_setup.py`, `domain/` | 설정 읽기, 로그, 데이터 모양 | 3-0 |
| `storage/image_store.py` | 이미지 파일 저장 | 3-1 |
| `storage/outbox.py`, `repository.py`, `sender.py` | 대기열, DB 쓰기, 재전송 | 3-2 |
| `camera/` | 샘플 영상 공급원(3-3), RTSP 카메라(3-8), 5대 관리 | 3-3, 3-8 |
| `core/` | 검사 흐름 제어 (화면과 무관) | 3-4 |
| `ui/` | PySide6 화면 (카메라와 DB를 직접 호출하지 않음) | 3-5, 3-6 |
| `storage/usb_export.py` | USB 백업, 운반 | 3-7 |
| `inference/` | ONNX Runtime 추론 | 6단계 |

의존 방향 규칙: `ui → core → camera/storage/inference`, 모든 모듈이 `domain`을 사용.
`ui`는 카메라와 DB를 직접 부르지 않고, `camera`와 `storage`는 서로를 모른다.
