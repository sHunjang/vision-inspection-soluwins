# DB 스키마 설계 (2-2)

> 구현: `src/vision_inspection/storage/sql/001_init.sql`, `002_roles.sql`
> 검증: `tests/test_db_schema.py` (임시 PostgreSQL을 띄워 17개 항목 확인)

## 1. 표 구성

```
defect_types ──┐
               ▼ (불량 유형 코드)
inspections ◀── images
 검사 1건        면별 이미지 (검사 1건당 최대 5장)
```

| 표 | 역할 | 행이 생기는 때 |
|---|---|---|
| `inspections` | 검사 1건의 요약: 제품 ID, AI 결과, 사람 결과 | 검사 시작 시 |
| `images` | 면 1~5번 각각의 이미지 상대 경로와 면별 AI 점수 | 촬영 후 |
| `defect_types` | 불량 유형 목록 (코드, 한글 이름) | 관리자가 추가 |
| `schema_version` | 구조 버전 기록 | 구조를 바꿀 때 |

## 2. 주요 열

### inspections
| 열 | 설명 |
|---|---|
| `inspection_id` (uuid, 기본키) | 프로그램이 만드는 ID. **DB가 아니라 프로그램이 만들기 때문에** 연결이 끊긴 동안에도 기록할 수 있고, 재전송해도 중복되지 않는다 |
| `product_id` (text) | 제품 식별자. 식별 방식이 미정이라 문자열로 둔다 |
| `started_at` | 촬영 시작 시각 |
| `ai_result`, `ai_score`, `ai_model` | AI 판정. 3단계(수집)에서는 비어 있다. `ai_model`은 어떤 모델로 판정했는지 추적용 |
| `human_result`, `defect_type`, `reviewed_at` | 사람이 확정한 결과. **AI 열과 분리**해서 과검/미검을 분석할 수 있다 |

### images
| 열 | 설명 |
|---|---|
| `(inspection_id, face)` 기본키 | 검사 1건의 같은 면은 1장만 |
| `rel_path` | 이미지 루트 기준 **상대 경로**. 서버 PC, USB, 개발 PC 어디서나 같은 경로로 통한다 |

## 3. DB가 스스로 막아주는 잘못된 입력

프로그램에 버그가 있어도 DB가 마지막 방어선이 된다.

| 규칙 | 막는 것 |
|---|---|
| `ng_requires_defect_type` | NG로 확정했는데 불량 유형이 없는 기록 |
| `review_fields_together` | 사람 판정만 있고 확정 시각이 없는 기록 |
| `face BETWEEN 1 AND 5` | 존재하지 않는 면 번호 |
| `rel_path_is_relative` | 절대 경로(`C:\`, `/`, `\\서버`)와 `..` 폴더 탈출 |
| 외래키 | 목록에 없는 불량 유형 |
| 기본키 | 같은 면 이미지가 두 번 들어가는 것 |

## 4. 재전송과 갱신 방식 (프로그램이 쓸 SQL의 모양)

같은 검사를 여러 번 보내도 안전해야 하므로 `INSERT ... ON CONFLICT (inspection_id) DO UPDATE`를 쓴다.

1. 촬영 직후: `inspections` 행(사람 판정 없음) + `images` 5행을 보낸다.
2. 사람이 확정하면: 같은 `inspection_id`로 `human_result`, `defect_type`, `reviewed_at`을 갱신한다.
3. 이 두 전송이 순서가 뒤바뀌거나 반복되어도 결과가 같아야 한다. (테스트 `test_idempotent_upsert`)

구현(`repository.py`)에서 정한 갱신 규칙:
- 사람 판정이 **있는** 기록이 오면 판정, 불량 유형, 확정 시각을 **세 개 함께** 바꾼다. (NG를 OK로 고치면 불량 유형도 지워진다)
- 사람 판정이 **없는** 기록(촬영 직후 기록)이 뒤늦게 다시 와도 이미 확정된 사람 판정은 지우지 않는다.
- AI 결과, 점수, 메모는 새 기록에 값이 있을 때만 바꾼다.
- 검사와 면 이미지 5장은 한 트랜잭션이다. 하나라도 실패하면 전부 저장되지 않는다.

## 5. 권한 (002_roles.sql)

| 계정 | 할 수 있는 것 | 할 수 없는 것 |
|---|---|---|
| 관리자(`postgres` 등) | 구조 변경, 백업, 삭제 | 프로그램이 이 계정으로 접속하지 않는다 |
| `vision_app` (프로그램용) | `inspections`, `images`에 조회/추가/수정, `defect_types` 조회 | **삭제, 구조 변경, 불량 유형 수정** |

- 비밀번호는 파일에 적지 않고 `psql -v app_password="'...'"`로 전달한다.
- `PUBLIC`의 스키마 권한을 회수하므로, **이 DB는 이 프로그램 전용**으로 쓴다.

## 6. 서버에 적용하는 순서 (7단계 배포 때 사용)

```powershell
# 1. DB 생성 (관리자 계정)
psql -h <서버> -U postgres -c "CREATE DATABASE vision"
# 2. 표 생성
psql -h <서버> -U postgres -d vision -f src\vision_inspection\storage\sql\001_init.sql
# 3. 프로그램 계정과 권한 (비밀번호는 실제 값으로 직접 입력, 기록 남기지 않기)
psql -h <서버> -U postgres -d vision -v app_password="'비밀번호'" -f src\vision_inspection\storage\sql\002_roles.sql
```

> 실제 서버 주소와 비밀번호는 이 문서와 Git에 적지 않는다.

## 7. 구조를 바꿀 때

- 이미 운영 중인 DB의 `001_init.sql`은 **수정하지 않는다.** `003_...sql`처럼 새 파일을 추가하고 `schema_version`에 기록한다.
- 불량 유형 추가는 SQL 파일을 바꾸지 않고 `defect_types`에 행을 넣으면 된다.

## 8. 알려진 한계와 다음에 정할 것

- 불량 유형 값은 CLAUDE.md의 검사 항목에서 뽑은 **임시 값**이다. 현장 확인 후 수정한다.
- 제품 식별 방식이 정해지면 `product_id` 형식 검사를 추가할 수 있다.
- 면별 AI 판정은 6단계에서 사용한다. 3단계에서는 비워 둔다.
- 시간 기준: `started_at`은 검사 프로그램 PC의 시계를 쓴다. 서버 PC와 DB 서버의 시계 차이가 크면 분석이 어긋나므로, 7단계에서 시간 동기화를 점검한다.
