# 코드 안내서

코드 리뷰 전에 **어떤 파일이 무슨 역할을 하는지** 먼저 파악하기 위한 문서입니다.
코드가 추가될 때마다 함께 갱신합니다. (마지막 갱신: 3-4 검사 흐름)

## 폴더 한눈에 보기

```
vision-inspection/
├─ src/vision_inspection/
│  ├─ config.py                설정 파일을 읽고 검사한다
│  ├─ logging_setup.py         로그 파일과 형식을 설정한다
│  ├─ domain/models.py         검사, 면 이미지, 판정의 데이터 모양
│  ├─ core/                    검사 흐름 (화면을 모른다)
│  │  └─ inspection_service.py 촬영 → 저장 → 기록 → 판정 확정
│  ├─ camera/                  카메라 계층 (저장소는 모른다)
│  │  ├─ base.py               프레임 공급원의 약속(인터페이스)과 프레임 데이터
│  │  ├─ file_source.py        샘플 이미지/영상을 카메라처럼 공급
│  │  ├─ manager.py            5대 관리, 촬영(snapshot), 오래된 프레임 거부
│  │  ├─ factory.py            설정에 맞는 공급원 5개 만들기
│  │  └─ sample_media.py       개발용 가짜 PCB 샘플 이미지 생성
│  └─ storage/                 저장 계층 (이미지, DB, 대기열)
│     ├─ image_store.py        이미지 파일 저장
│     ├─ records.py            검사 기록 <-> JSON 변환
│     ├─ outbox.py             재전송 대기열 (파일)
│     ├─ repository.py         PostgreSQL 쓰기 (SQL은 여기에만)
│     ├─ sender.py             대기열 -> DB 전송 스레드 (재시도)
│     └─ sql/
│        ├─ 001_init.sql       표와 규칙을 만든다
│        └─ 002_roles.sql      프로그램 전용 DB 계정과 권한을 만든다
├─ tests/                      각 코드를 검증하는 pytest (test_*.py)
│  ├─ conftest.py              여러 테스트가 같이 쓰는 준비물 (임시 PostgreSQL)
│  └─ fakes.py                 실제 부품 대신 끼우는 가짜 저장소와 도우미
├─ pyproject.toml              pytest 설정 (src 폴더를 import 경로에 추가)
├─ configs/config.example.yaml 설정 예시 (실제 값은 config.local.yaml)
├─ scripts/                    보조 스크립트 (환경 확인, 샘플 이미지 생성)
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
- **하는 일**: 위 두 SQL을 적용한 임시 DB에서 규칙이 지켜지는지 17개 항목을 확인한다.
- **핵심 포인트**: 임시 DB는 `tests/conftest.py`가 만든다. 운영 DB나 개발 PC에 설치된 기존 PostgreSQL을 건드리지 않는다.
- **실행**: `pytest tests\test_db_schema.py`

### `tests/conftest.py`, `tests/fakes.py`
- `conftest.py`의 `pg`: 임시 폴더에 별도 PostgreSQL을 띄우고 스키마를 적용한다. 테스트 전체에서 **한 번만** 띄우고 끝나면 끄고 지운다. PostgreSQL이 없는 PC에서는 이를 쓰는 테스트를 자동으로 건너뛴다.
- `fakes.py`: 실제 부품 대신 끼우는 가짜들. `FakeRepository`(DB 대신 메모리에 모음, 일부러 실패시킬 수 있음), `StaticSource`(정해 둔 프레임과 상태를 돌려주는 가짜 카메라), `make_inspection()`, `make_frame()`.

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

### `src/vision_inspection/storage/records.py`
- **하는 일**: 검사 기록(`Inspection`)을 JSON 문서로 바꾸고 되돌린다. 대기열 파일의 내용이 된다.
- **핵심 포인트**:
  - **시간대가 없는 시각은 거부**한다. DB가 어느 나라 시간으로 읽을지 모호하기 때문이다.
  - 깨진 문서는 어떤 이유든 `RecordError` 하나로 모아서 알린다. 호출하는 쪽이 한 가지 오류만 다루면 된다.
  - 검사 ID(UUID)가 그대로 유지된다. 재전송 중복 방지의 열쇠다.
- **테스트**: `tests/test_records.py`

### `src/vision_inspection/storage/outbox.py`
- **하는 일**: DB에 보낼 기록을 파일로 먼저 쌓아 두는 **대기열**. 기록 1건이 JSON 파일 1개다.
- **핵심 포인트**:
  - 이미지 저장과 같은 방식(임시 파일 → 디스크 반영 → 이름 변경)이라 전원이 꺼져도 반쪽 파일이 남지 않는다. 시작할 때 남은 임시 파일은 지운다.
  - 파일 이름이 `시간순번_검사ID_무작위.json`이라 이름순 = 만든 순서다. 시계가 뒤로 가도 순번이 항상 커지게 해서 순서가 뒤집히지 않는다.
  - 보낼 수 없는 기록은 지우지 않고 `_failed` 폴더로 옮기며, 이유를 옆에 `.reason.txt`로 적어 둔다.
  - 여러 스레드가 동시에 넣어도 안전하다.
- **테스트**: `tests/test_outbox.py`

### `src/vision_inspection/storage/repository.py`
- **하는 일**: PostgreSQL에 검사 1건과 5면 이미지를 **한 트랜잭션**으로 저장한다. 프로젝트의 SQL은 이 파일에만 있다.
- **핵심 포인트**:
  - **재전송 안전**: `INSERT ... ON CONFLICT DO UPDATE`라서 같은 기록을 몇 번 보내도 한 건만 남는다.
  - **사람 판정 보호**: 뒤늦게 도착한 "촬영 직후 기록"(사람 판정 없음)이 이미 확정된 사람 판정을 지우지 않는다. 판정, 불량 유형, 확정 시각은 항상 함께 바뀐다. NG를 OK로 고치면 불량 유형도 함께 지워진다.
  - **오류 두 종류**: 연결 문제 등은 `TransientDbError`(나중에 재시도), 기록 자체가 잘못된 경우(규칙 위반, 없는 불량 유형)는 `PermanentDbError`(재시도해도 소용없음). **애매한 오류(권한, 표 없음)는 일시적으로 취급**한다. 기록을 잃는 것보다 계속 보관하는 쪽이 안전하기 때문이다.
  - 연결이 끊기면 다음 호출에서 자동으로 다시 연결한다.
  - `Repository`(약속)와 `PostgresRepository`(실제 구현)가 분리되어 있어 테스트에서 가짜로 바꿔 끼운다.
- **테스트**: `tests/test_repository.py` (임시 PostgreSQL에 실제로 쓰고 읽어서 확인)

### `src/vision_inspection/storage/sender.py`
- **하는 일**: 대기열의 기록을 DB로 보내는 백그라운드 스레드. 검사 화면과 흐름을 막지 않는다.
- **핵심 포인트**:
  - **순서대로** 보낸다. 앞 기록이 막히면 뒤 기록도 기다린다. (순서가 뒤집혀 오래된 상태가 최신 상태를 덮는 일 방지)
  - 연결 문제는 **포기하지 않고** 2초 → 4초 → 8초 … 최대 60초 간격으로 계속 시도한다. 성공하면 간격을 처음으로 되돌린다.
  - 영구 오류와 깨진 파일은 `_failed`로 옮기고 **나머지는 계속** 보낸다.
  - 전송은 됐는데 파일을 지우기 전에 꺼져도, 다시 보내면 DB가 같은 결과로 처리한다.
  - 상태(`SenderStatus`: 연결 여부, 대기/보관 건수, 마지막 성공 시각, 마지막 오류)를 알려주는 함수를 받는다. 같은 오류가 반복되는 동안에는 알림을 한 번만 보낸다.
  - `process_once()`로 스레드 없이 한 건씩 처리할 수 있어 테스트하기 쉽다.
- **테스트**: `tests/test_sender.py`

### `src/vision_inspection/core/inspection_service.py`
- **하는 일**: 검사 1건의 진행을 관리한다. **촬영 → 이미지 저장 → 기록 대기열 → 사람 판정 확정**의 순서를 한 곳에서 책임진다. 화면(PySide6)을 import하지 않는다.
- **상태**: `IDLE`(촬영 대기) → `CAPTURING`(촬영 중) → `AWAITING_REVIEW`(판정 대기) → 확정하면 `IDLE`. 한 번에 한 건만 진행하고, 지금 상태에서 할 수 없는 동작은 `InvalidStateError`로 거부한다.
- **주요 동작**:

| 메서드 | 하는 일 |
|---|---|
| `start_inspection(제품ID)` | 촬영해서 5면 저장, '미확정' 기록을 대기열에 넣는다 |
| `confirm(OK/NG, 불량유형)` | 사람 판정 확정. 같은 검사 ID로 기록을 한 번 더 쓴다 |
| `cancel()` | 판정 없이 대기로 돌아간다 (기록은 미확정으로 남음) |
| `recapture()` | 같은 제품을 다시 촬영한다 |
| `amend_last(...)` | 직전에 확정한 판정을 고친다 |

- **핵심 포인트**:
  - **이미지를 먼저 저장하고 그다음 기록**한다. 이미지가 하나라도 저장에 실패하면 촬영 전체를 실패로 처리하고 기록을 쓰지 않는다. (사진 없는 기록이 DB에 생기지 않게)
  - **촬영 직후 '미확정' 기록을 바로 대기열에 넣는다.** 작업자가 취소하거나 프로그램이 꺼져도 촬영 사실은 남는다. 그래서 Esc(취소)도 기록을 지우지 않는다.
  - **확정 실패에 강하다.** 복사본에 판정을 적용한 뒤 기록하므로, 기록에 실패해도 원본이 오염되지 않고 작업자는 판정 대기 상태에서 다시 시도할 수 있다. NG에 불량 유형이 없으면 상태 변화 없이 거부한다.
  - **촬영 전 점검**: 제품 ID가 비었으면 사진을 찍기 전에 거부한다. 디스크 여유가 1GB 미만이면 촬영을 막고, 경고 기준(`alert.disk_free_warn_gb`) 미만이면 경고만 알린다.
  - **면 누락 정책**: 기본은 5면이 모두 되어야 촬영한다. 설정 `inspection.allow_missing_faces`가 켜져 있으면 되는 면만 촬영하고 경고한다. (쓸 수 있는 면이 하나도 없으면 어떤 설정이든 거부)
  - **교착 방지**: 화면에 알리는 함수(`on_event`)는 락 **밖에서** 부른다. 알림을 받은 쪽이 서비스를 다시 호출해도 멈추지 않는다.
  - 카메라, 저장, 대기열을 **약속(Protocol)으로만** 안다. 테스트에서는 가짜 카메라를 끼운다.
- **테스트**: `tests/test_inspection_service.py` (29개. 락 안에서 알림을 보내는 버그를 일부러 되살려서 테스트가 실제로 잡는지도 확인함)

### `src/vision_inspection/camera/base.py`
- **하는 일**: 카메라 1대(공급원)가 지켜야 할 **약속**(`FrameSource`)과 프레임 데이터(`Frame`), 연결 상태(`SourceState`)를 정의한다.
- **핵심 포인트**:
  - 실제 카메라와 샘플 영상이 같은 약속을 지키므로, 검사 흐름은 어느 쪽인지 모른 채 쓴다. (콘센트 규격만 맞으면 어떤 가전도 꽂을 수 있는 것과 같다)
  - `Frame`에는 **받은 시각**(`received_at`)이 붙는다. "이 화면이 몇 초 전 것인가"를 재서 지연된 화면을 걸러내는 데 쓴다.
  - 상태: 멈춤 / 연결 중 / 연결됨 / 끊김.

### `src/vision_inspection/camera/file_source.py`
- **하는 일**: 샘플 이미지 폴더, 이미지 파일, 영상 파일을 카메라처럼 일정한 속도로 내보낸다. 카메라 없이 개발하고 테스트하기 위한 것이다.
- **핵심 포인트**:
  - 경로가 없으면 '끊김'으로 두고 주기적으로 다시 연다. 실제 카메라의 **재연결**을 흉내낸다.
  - `simulate_outage(True)`로 카메라가 끊긴 상황을 일부러 만들 수 있다. 프레임 갱신이 멈춰서 "오래된 프레임을 거부하는지" 시험할 수 있다.
  - 내보내는 프레임은 **읽기 전용 복사본**이라 받아간 쪽이 실수로 고칠 수 없다.
  - 한글 경로 이미지도 읽는다. (`cv2.imread`는 Windows 한글 경로에서 실패하므로 바이트로 읽어서 해석)
- **테스트**: `tests/test_file_source.py`

### `src/vision_inspection/camera/manager.py`
- **하는 일**: 5대를 한꺼번에 시작/정지하고, 촬영 순간에 5면의 최신 프레임을 가져온다(`snapshot()`).
- **핵심 포인트**:
  - **오래된 프레임은 인정하지 않는다.** RTSP 카메라는 버퍼 때문에 몇 초 전 화면을 줄 수 있고, 그 화면으로 검사하면 다른 제품을 판정하게 된다. 허용 시간(`camera.max_frame_age_ms`)을 넘으면 그 면은 쓰지 않고 이유를 알린다.
  - 연결이 끊긴 카메라는 마지막 프레임이 신선해 보여도 쓰지 않는다.
  - **한 대가 고장 나도 나머지는 계속** 동작한다. 시작/정지에 한 대가 실패해도 다음 대로 넘어간다.
  - 촬영 결과(`Snapshot`)는 "쓸 수 있는 프레임"과 "못 쓴 면과 이유"를 함께 담는다. 일부 면이 빠져도 촬영을 허용할지는 `core`가 설정(`allow_missing_faces`)으로 결정한다.
  - 모든 면을 **같은 기준 시각**으로 판단한다. (시계를 한 번만 읽는다)
- **테스트**: `tests/test_camera_manager.py` (실제 샘플 공급원 5개로 "한 대 끊김 → 그 면만 빠짐 → 복구" 흐름도 확인)

### `src/vision_inspection/camera/factory.py`
- **하는 일**: `camera.mode`가 `file`이면 `sample_dir/face1~5`에서 샘플 공급원 5개를 만든다. `rtsp`이면 `hosts` 5개로 `RtspSource` 5개를 만든다. 로그용 이름에는 계정을 넣지 않는다. `usb`이면 `usb_devices` 번호 5개로 `UsbSource` 5개를 만든다.

### `src/vision_inspection/camera/sample_media.py`, `scripts/make_sample_media.py`
- **하는 일**: 카메라 없이 개발할 수 있도록 가짜 PCB 그림(기판, 부품, 나사 구멍, 스티커)을 만든다. 실제 제품 사진이 아니다.
- **사용법**: `python scripts\make_sample_media.py D:\vision-data\samples` 실행 후, `config.local.yaml`에서 `camera.mode: "file"`, `camera.sample_dir`를 그 폴더로 지정한다.
- **핵심 포인트**: 같은 입력이면 같은 그림이 나온다. 이미지 크기에 비례해서 그리므로 작은 이미지에서도 동작한다.
- **테스트**: `tests/test_sample_media.py`

### `src/vision_inspection/storage/__init__.py`
- 저장 계층 패키지 표시 파일.

### `src/vision_inspection/app.py`, `__main__.py`
- **하는 일**: 프로그램을 **조립**하는 유일한 곳. 설정을 읽어 카메라, 저장, 대기열, 재전송, 검사 흐름, 화면을 만들어 서로 연결한다. `python -m vision_inspection [--config 경로]`로 실행한다.
- **핵심 포인트**: `camera`, `storage`, `core`, `ui`를 모두 아는 곳은 여기뿐이다. 화면에 필요한 "카메라 영상", "저장 이미지 읽기", "상태 정보"는 여기서 함수로 만들어 넘긴다. 설정 오류는 종료 코드 2, 시작 실패는 3과 함께 창으로 이유를 보여 준다.

### `src/vision_inspection/ui/` (검사 화면)
- `theme.py`: 색(팔레트), 글꼴, 전체 스타일시트. 색은 의미가 있을 때만(OK 초록, NG 빨강, 경고 노랑, 선택 파랑) 쓴다.
- `ports.py`: 화면이 받는 데이터 모양(`CameraView`, `StatusInfo`). 화면이 camera, storage를 import 하지 않게 하는 경계.
- `widgets.py`: `VideoTile`(영상 칸), `ProductEdit`(Space를 단축키로 넘기는 입력칸), `ShortcutButton`(이름 + 키 표시 버튼), `CameraDots`(카메라 5개 점).
- `bridge.py`: core의 알림(다른 스레드)을 Qt 신호(메인 스레드)로 바꾸고, 오래 걸리는 촬영을 백그라운드로 돌린다.
- `inspection_view.py`: 검사 화면. 영상 격자를 화면 폭 전체로 크게 두고, 판정은 아래 한 줄(상태 글자, OK/NG 큰 버튼, 작은 보조 버튼)로 모았다. 불량 유형 버튼 줄은 NG 를 누를 때만 나타난다. 보여주고 입력만 받는다. 촬영 시작/확정/수정/취소는 모두 `InspectionService`를 부른다. 조작: Space 촬영, Enter 확정, N NG, 1~5 불량 유형, Esc, Ctrl+Z 직전 수정, R 다시 촬영, Alt+1~5 확대.
- `main_window.py`: 창과 하단 상태 표시줄(카메라, DB, 대기 건수, 디스크, USB). 1초마다 갱신하고, 이상일 때만 색이 붙는다. 창을 닫으면 스레드를 정리한다.
- `domain/defects.py`: 불량 유형 기본 목록(DB 시드와 동일). 3-6에서 DB에서 읽도록 바꿀 예정.
- **테스트**: `tests/test_ui_inspection.py` (화면 없이 offscreen 모드, 샘플 영상으로 촬영부터 확정까지)

### `src/vision_inspection/ui/` (이력, 상태 화면 - 3-6)
- `history_view.py` (화면 B): 기간, 제품 ID, 결과(전체/OK/NG/미확정)로 조회하고, 행을 고르면 저장된 5면 이미지(더블클릭 확대)와 현재 판정을 보여준다. 판정 수정(OK/NG, 불량 유형, 메모)을 저장한다. DB 일은 `HistoryPort`로만 한다.
  - 수정은 **검사 중이거나 DB로 못 보낸 기록(대기열)이 있으면 막는다.** 대기열의 옛 기록이 나중에 도착해 방금 고친 판정을 덮어쓰는 일을 피하기 위해서다.
  - 조회는 버튼을 누른 즉시 실행한다(별도 스레드 없음). DB가 끊겨 있으면 최대 5초 뒤 오류 문구가 나온다.
- `status_view.py` (화면 C): 맨 위에 '모두 정상' 또는 '확인 필요: ...' 한 줄 요약(카메라, DB, 전송 대기와 불가, 디스크, AI 모델 기준). 그 아래에 카메라 5대(연결 상태, 마지막 화면 시각), DB(연결, 대기열, 보관 건수, 마지막 성공/오류), 저장소(경로, 디스크 여유), USB, 최근 경고/오류 로그. 읽기 전용. 이 탭이 열려 있을 때만 1초마다 갱신한다.
- `main_window.py`: 맨 위 탭 줄(검사 F1, 이력 F2, 상태 F3)과 화면 전환. 이력과 상태는 열 때마다 최신 정보로 갱신한다.
- `ports.py`: `HistoryPort`(화면이 DB에 요청하는 일), `DetailedStatus`, `CameraDetail` 추가.

### `src/vision_inspection/domain/history.py`
- 이력 조회 조건(`HistoryFilter`), 목록 한 줄(`HistoryRow`), 오류(`HistoryError`). 화면과 저장소가 함께 쓰는 데이터 모양.

### `src/vision_inspection/storage/history_repository.py`
- **하는 일**: PostgreSQL에서 이력을 읽고(`search`, `face_paths`, `defect_types`), 사람 판정을 고친다(`update_review`). SQL은 이 파일과 `repository.py`에만 있다.
- **핵심 포인트**: 쓰기용 `PostgresRepository`와 **연결을 따로** 쓴다. 조회가 느려도 재전송이 막히지 않는다. 기간은 PC 현지 날짜로 받아 시간대를 붙여 비교한다. 제품 ID 검색의 `%`, `_`는 글자로 취급한다. 오류는 모두 한국어 `HistoryError`로 바꿔 화면이 그대로 보여준다. 최대 500건.
- **테스트**: `tests/test_history_repository.py` (임시 PostgreSQL 사용), `tests/test_ui_history_status.py` (가짜 DB로 화면 동작)

### `src/vision_inspection/logging_setup.py` (추가)
- `recent_problems()`: 오늘 로그 파일 끝부분에서 경고 이상 줄을 20줄 뽑는다. 상태 화면의 "최근 경고, 오류"에 쓴다.

### `src/vision_inspection/app.py` (변경)
- 시작할 때 DB에서 불량 유형을 읽는다. 읽지 못하면(DB 끊김, 빈 목록) 기본 목록을 쓰고 로그를 남긴다. 검사는 DB 없이도 시작되어야 하기 때문이다. 이력/상태 화면과 수정 차단 규칙(`edit_blocker`)도 여기서 연결한다.

### `src/vision_inspection/camera/rtsp_source.py` (3-8)
- **하는 일**: IP 카메라 1대에서 RTSP로 프레임을 받는다. `FileSource`와 같은 약속(`FrameSource`)을 지키므로 나머지 코드는 어느 쪽인지 모른다.
- **핵심 포인트 (RTSP의 '지연된 화면' 문제)**:
  - 읽기 스레드가 쉬지 않고 읽어서 버퍼를 비우고 **가장 최근 1장만** 보관한다. 프레임마다 받은 시각을 붙이고, `CameraManager`가 오래된 프레임을 거부한다.
  - 읽기 자체가 멈춰도(케이블 빠짐 등) 3초 동안 새 프레임이 없으면 상태를 '끊김'으로 알린다.
  - 끊기면 1초에서 10초까지 간격을 늘리며 재연결한다. 재연결 횟수는 상태 화면에 나온다. 한 대의 문제는 다른 카메라에 영향을 주지 않는다.
  - FFmpeg 옵션: TCP로 받고, 연결과 읽기는 5초 안에 안 되면 포기한다.
- **보안**: 계정과 비밀번호는 접속 주소 안에만 있다. 로그, `repr`, 화면에는 계정 없는 주소만 쓴다. 비밀번호의 특수문자는 주소 규칙에 맞게 인코딩한다.
- **테스트**: `tests/test_rtsp_source.py` (가짜 읽기 도구로 연결, 끊김, 재연결, 읽기 멈춤, 비밀번호 노출 여부. 영상 파일을 같은 FFmpeg 경로로 여는 실물 확인 1개)
- **한계**: 실제 카메라로는 아직 확인하지 못했다. 현장에서 `scripts\check_cameras.py`로 먼저 확인한다.

### IP 카메라와 USB 카메라 섞어 쓰기 (`camera.mode: "mixed"`)
- **하는 일**: 면마다 카메라 종류를 따로 정한다. 설정 `camera.faces` 에 면 1~5번 순서로 5개를 적는다: `{type: rtsp, host: ...}`, `{type: usb, device: 번호}`, `{type: file, path: ...}`.
- **공통 값**: IP 카메라의 `username`, `password`, `rtsp_port`(기본 554), `rtsp_path` 는 `camera` 에 한 번 적으면 모든 IP 면이 쓰고, 면마다 다르면 그 줄에 `username`, `password`, `port`, `path` 를 적는다. USB 의 `usb_width`, `usb_height`, `usb_fps` 도 공통이다.
- **검사하는 것**: 면이 정확히 5개인지, 종류가 맞는지, USB 장치 번호가 겹치지 않는지, 예시 값(`*.example.invalid`)이 남아 있지 않은지. 어긋나면 면 번호와 항목 이름을 알려 주며 시작하지 않는다.
- **샘플 경고**: 샘플 영상(`file`)을 쓰는 면이 하나라도 있으면(`file` 모드 포함) 화면 맨 위에 주황색 경고 줄과 창 제목, 시작 로그에 "샘플 영상 사용 중 (면 N)" 이 나온다. 실제 카메라인 줄 알고 가짜 이미지를 모으는 실수를 막기 위한 것이다.
- **코드 위치**: 설정 읽기 `config.py`(`FaceCameraConfig`, `_parse_mixed_camera`), 공급원 만들기 `camera/factory.py`(`_mixed_source`), 경고 `app.py`(`_sample_banner`), 표시 `ui/main_window.py`(`banner`).

### `src/vision_inspection/camera/usb_source.py` (USB 카메라)
- **하는 일**: USB 카메라(UVC, 웹캠 형식) 1대에서 프레임을 받는다. 읽기 스레드, 최신 프레임, 끊김 감지, 재연결은 `RtspSource`를 그대로 물려받고, **연결 방법만** 장치 번호(0, 1, 2 ...)로 바꾼 것이다.
- **설정**: `camera.mode: "usb"`, `camera.usb_devices: [면1의 번호, ..., 면5의 번호]`(서로 다른 0 이상 정수 5개), 선택으로 `usb_width`, `usb_height`, `usb_fps`(0이면 카메라 기본값). usb 모드에서는 주소, 계정, 비밀번호가 필요 없다.
- **알아둘 점**:
  - 장치 번호는 Windows가 정한다. **카메라를 다른 포트에 꽂으면 번호가 바뀔 수 있다.** 면마다 꽂는 포트를 고정하고, 바뀌었다면 아래 찾기 도구로 다시 확인한다.
  - USB 2.0은 한 컨트롤러에 여러 대를 꽂으면 대역폭이 모자라 화면이 끊긴다. MJPG(압축)를 요청하지만, 5대는 USB 컨트롤러를 나눠 꽂는 것이 안전하다. 허브 사용은 현장에서 확인이 필요하다.
  - 카메라 모델에 따라 요청한 크기와 프레임 수를 지원하지 않을 수 있다. 실제로 받은 크기는 점검 스크립트에 나온다.
- **테스트**: `tests/test_usb_source.py`, `tests/test_config.py`(USB 설정 검증). 실제 USB 카메라로는 아직 확인하지 못했다.

### `scripts/check_cameras.py`
- **하는 일**: 설정 파일의 카메라 5대에 연결해 상태, 화면 크기, 초당 프레임 수를 보여주고 사진을 저장한다. 주소와 계정은 출력하지 않는다.
- **USB 장치 번호 찾기**: `python scripts\check_cameras.py --scan-usb --out ..\vision-data\usb-scan` 은 번호 0~9를 열어 보고, 열리는 번호마다 사진을 저장한다. 사진을 보고 "이 번호가 어느 면 카메라"인지 정해 `usb_devices`에 적는다.
- **사용법**: `python scripts\check_cameras.py --seconds 10 --out ..\vision-data\camera-check` (설정은 `configs\config.local.yaml`)

### `src/vision_inspection/storage/usb_export.py`, `domain/usb.py` (3-7)
- **하는 일**: 사람이 상태 화면의 버튼을 눌렀을 때만 실행된다. 검사와 별개이고 검사를 막지 않는다.
  - **백업(A)**: 이미지 폴더, 대기열 폴더(`_failed` 포함), `pg_dump` 결과를 `USB:/vision-backup/`(`images/`, `outbox/`, `db/`)로 복사한다.
  - **운반(B)**: 기간 안에 **사람이 확정한** 검사의 이미지와 `manifest.csv`(검사 ID, 제품 ID, 시각, 면, 상대 경로, 사람 판정, 불량 유형, AI 판정, 메모)를 `USB:/vision-export/시작일_끝일/`로 내보낸다. 엑셀에서 한글이 깨지지 않게 BOM을 붙인다. 개발 PC에서 4단계 학습 데이터를 만들 때 쓴다.
- **안전 장치**:
  - 파일을 `.part`로 먼저 쓰고 `fsync` 후 크기를 확인한 뒤 이름을 바꾼다. 잘못된 파일이 정상 파일처럼 남지 않는다.
  - 같은 크기의 파일이 이미 있으면 건너뛴다. USB를 중간에 뽑아도 다시 실행하면 이어서 된다.
  - 시작 전에 USB 여유 공간을 확인한다. 연속 5번 실패하면 USB가 빠진 것으로 보고 멈춘다. 중지 버튼으로 취소할 수 있다.
  - 원본(이미지, 대기열)은 읽기만 한다. 지우거나 옮기지 않는다.
  - DB 비밀번호는 명령줄이 아니라 환경 변수(`PGPASSWORD`)로만 `pg_dump`에 넘긴다.
  - `pg_dump`가 없거나 실패해도 이미지 백업 결과는 유지하고 경고만 남긴다.
- **알아둘 것**: 백업 DB 파일은 실행할 때마다 새 파일이 생긴다(자동 삭제 없음). 오래된 것은 직접 정리한다. 서버 PC에 PostgreSQL 클라이언트(`pg_dump`)가 필요하고, 서버 버전보다 낮으면 실패할 수 있다(오류 문구가 화면에 나온다).
- **테스트**: `tests/test_usb_export.py` (임시 폴더를 USB처럼 사용, 임시 PostgreSQL로 실제 덤프), `tests/test_history_repository.py`(내보내기 조회), `tests/test_ui_history_status.py`(버튼 동작)

### `src/vision_inspection/ui/` (USB 부분 - 3-7)
- `status_view.py`의 USB 구역: 상태, 마지막 결과, 진행, `백업 실행`/`중지` 버튼, 기간과 `내보내기` 버튼. USB가 연결되어 있고 작업 중이 아닐 때만 시작 버튼이 켜진다.
- `bridge.py`의 `JobBridge`: 결과가 있는 오래 걸리는 작업을 백그라운드로 실행하고 결과를 신호로 돌려준다.
- 상태 표시줄의 USB 칸에는 `F: 연결됨`, `F: 없음`, `-`(설정 없음)이 나온다.

### `src/vision_inspection/inference/` (AI 추론 - 5~6단계 준비)
서버 PC 에서 돌아가는 코드라 **PyTorch 를 쓰지 않는다**(ONNX Runtime, OpenCV, NumPy 만). 실제 학습한 모델이 없어서 가짜 ONNX 모델로 검증했다.
- `base.py`: 추론기 약속(`Inferencer`)과 결과 모양. 면별 판정(`FaceVerdict`)의 점수는 `원래 점수 ÷ 기준값`이라 **1.0 이상이면 이상**이다. 면마다 점수 크기가 달라도 같은 기준으로 비교하려는 것이다. 검사 1건은 **한 면이라도 이상이면 NG**, 점수는 면 중 가장 큰 값이다.
- `onnx_runtime.py`: 면별 모델 실행(CPU). 입력은 BGR 이미지를 모델 크기로 줄여 RGB, 0~1, mean/std 정규화, NCHW 로 바꾼다. 출력은 숫자 1개이거나 이상 지도면 **최댓값**을 점수로 쓴다. 점수가 NaN 이면 OK 로 넘기지 않고 예외를 낸다. 한 면이라도 실패하면 일부 면만의 결과로 OK 를 내지 않는다.
- `loader.py`: 모델 폴더(`face1~5/model.onnx` + `model.json`)를 읽고 검사한다. 없는 면은 AI 판정을 하지 않고, **있는데 잘못된 면은 조용히 무시하지 않고 오류**를 낸다.
- **모델 약속 (5단계에서 ONNX 로 변환할 때 맞춘다)**: 입력 1개 `[1,3,H,W]` float32. `model.json` 에 `version`, `threshold`(기준값), `input_size`([H, W])는 필수, `mean`, `std`, `score_output` 은 선택. 기준값은 5단계에서 시험용 정상/불량 이미지로 정한다.
- **연결**: `core` 가 촬영 직후 AI 판정을 하고 결과를 기록(`ai_result`, `ai_score`, `ai_model`, 면별 `ai_*`)에 적는다. **AI 가 실패해도 촬영과 사람 판정은 계속**되고 화면에 알린다. 설정 `ai.model_dir` 이 비어 있으면 v0.1 과 똑같이 수집만 한다. 모델 파일이 잘못되면 AI 없이 시작하되 화면 안내 줄과 상태 탭의 `AI 모델` 에 오류를 보인다.
- **화면**: 검사 화면의 `AI 판정`, `AI 점수` 에 표시한다(NG 만 빨강). AI 와 사람의 판정이 달라도 둘 다 기록된다(과검, 미검 분석용).
- **테스트**: `tests/test_inference.py`(가짜 ONNX 모델 29개), `tests/test_inspection_service.py`(AI 연결 6개), `tests/test_integration.py`(AI NG + 사람 OK 가 DB 에 둘 다 남는지, 잘못된 모델에서도 수집 계속)
- **아직 없는 것**: 실제 모델, 기준값, 추론 시간 측정(5단계), AI 와 사람이 다른 행의 이력 화면 표식(6단계).

### `src/vision_inspection/dataset/` (4단계 데이터 정제 도구)
개발 PC 에서만 쓰는 도구다. 검사 프로그램 실행에는 쓰이지 않는다. 사용 절차는 `docs/data-collection.md`.
- `manifest.py`: USB 내보내기가 만든 `manifest.csv` 를 읽고 검증한다. 면 번호, 판정, 경로(`..` 탈출 금지)가 잘못된 줄은 줄 번호와 함께 거부한다.
- `quality.py`: 이미지 품질 검사. 읽을 수 없음, 너무 어두움/밝음, 초점 흐림(라플라시안 분산), 같은 면에서 크기가 다름, 중복(파일 해시). 기준값은 `QualityLimits` 로 조절한다.
- `build.py`: 확정된 이미지를 면별 `normal`(학습), `normal_test`(시험), `abnormal/<불량유형>`(평가용) 폴더로 복사한다. 나누기는 검사 ID 의 해시로 정해 항상 같은 결과이고, 한 검사의 이미지는 같은 쪽에 간다. 모든 이미지의 포함/제외 이유를 `dataset_report.csv` 에 남긴다. 출력 폴더가 비어 있지 않으면 거부하고, 원본 내보내기 폴더는 읽기만 한다.
- `scripts/prepare_dataset.py`: 위 기능을 실행하는 명령. 면별 개수 표와 경고(학습용 정상 50장 미만, 불량 없음, 20% 이상 제외)를 출력한다.
- **알아둘 것**: 품질 기준(밝기 25~235, 선명도 15)과 '학습용 정상 50장' 은 임시값이다. 실제 현장 이미지와 5단계 시험 결과를 보고 조정한다.
- **테스트**: `tests/test_dataset.py`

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
| ~~`storage/outbox.py`, `records.py`, `repository.py`, `sender.py`~~ | 대기열, DB 쓰기, 재전송 | 3-2 **완료** |
| ~~`camera/` 샘플 공급원, 5대 관리~~ | 샘플 영상 공급원, 5대 관리 | 3-3 **완료** |
| ~~`camera/rtsp_source.py`~~ | RTSP 실제 카메라 (읽기 스레드, 최신 프레임, 재연결) | 3-8 **완료** |
| ~~`core/`~~ | 검사 흐름 제어 (화면과 무관) | 3-4 **완료** |
| ~~`ui/` 검사 화면~~ | PySide6 화면 (카메라와 DB를 직접 호출하지 않음) | 3-5 **완료** |
| ~~`ui/` 이력, 상태 화면~~ | 이력 조회, 상태 모니터링 | 3-6 **완료** |
| ~~`storage/usb_export.py`~~ | USB 백업, 운반 | 3-7 **완료** |
| ~~`inference/`~~ | ONNX Runtime 추론 (모델 없이 구조와 연결만 먼저 완료) | 5~6단계 준비 **완료** |

의존 방향 규칙: `ui → core → camera/storage/inference`, 모든 모듈이 `domain`을 사용.
`ui`는 카메라와 DB를 직접 부르지 않고, `camera`와 `storage`는 서로를 모른다.
