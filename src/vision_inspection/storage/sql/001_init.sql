-- 001_init.sql : 검사 기록 DB의 처음 구조 (PostgreSQL 16)
-- 설계 문서: docs/design/db-schema.md
-- 실행 주체: DB 관리자 계정 (프로그램용 계정이 아님)

BEGIN;

-- 스키마 버전 기록. 나중에 구조를 바꿀 때 어디까지 적용했는지 알기 위한 표
CREATE TABLE schema_version (
    version     integer     PRIMARY KEY,
    description text        NOT NULL,
    applied_at  timestamptz NOT NULL DEFAULT now()
);

-- 불량 유형 목록. 코드를 고치지 않고 행 추가만으로 유형을 늘릴 수 있게 별도 표로 둔다.
-- 아래 값은 CLAUDE.md의 검사 항목에서 뽑은 "임시" 값이며, 현장 확인 후 바꾼다.
CREATE TABLE defect_types (
    code    text    PRIMARY KEY,
    name_ko text    NOT NULL,
    active  boolean NOT NULL DEFAULT true
);

-- 검사 1건 = 제품 1개를 1번 촬영하고 판정한 기록
CREATE TABLE inspections (
    inspection_id uuid        PRIMARY KEY,           -- 프로그램이 만든 UUID. 재전송해도 중복되지 않게 하는 열쇠
    product_id    text        NOT NULL,              -- 제품 식별자 (바코드, 시리얼 등. 방식 미정이라 문자열)
    started_at    timestamptz NOT NULL,              -- 촬영 시작 시각 (프로그램 PC 기준)

    ai_result     text        CHECK (ai_result IN ('OK', 'NG')),
    ai_score      real,                              -- 5면 종합 이상 점수
    ai_model      text,                              -- 판정에 쓴 모델 버전 (재학습 추적용)

    human_result  text        CHECK (human_result IN ('OK', 'NG')),
    defect_type   text        REFERENCES defect_types (code),
    reviewed_at   timestamptz,                       -- 작업자가 확정한 시각
    note          text,

    created_at    timestamptz NOT NULL DEFAULT now(),  -- DB에 처음 들어온 시각
    updated_at    timestamptz NOT NULL DEFAULT now(),

    -- 사람이 NG로 확정했다면 불량 유형이 반드시 있어야 한다
    CONSTRAINT ng_requires_defect_type
        CHECK (human_result IS DISTINCT FROM 'NG' OR defect_type IS NOT NULL),
    -- 사람 판정과 확정 시각은 함께 있거나 함께 없어야 한다
    CONSTRAINT review_fields_together
        CHECK ((human_result IS NULL) = (reviewed_at IS NULL))
);

-- 면별 이미지. 검사 1건에 면 1~5번이 각각 최대 1장
CREATE TABLE images (
    inspection_id uuid        NOT NULL REFERENCES inspections (inspection_id),
    face          smallint    NOT NULL CHECK (face BETWEEN 1 AND 5),
    rel_path      text        NOT NULL,              -- 이미지 루트 기준 상대 경로. 절대 경로는 저장하지 않는다
    captured_at   timestamptz NOT NULL,
    ai_result     text        CHECK (ai_result IN ('OK', 'NG')),
    ai_score      real,                              -- 이 면의 이상 점수
    created_at    timestamptz NOT NULL DEFAULT now(),

    PRIMARY KEY (inspection_id, face),
    -- 절대 경로(드라이브 문자, 역슬래시 시작, 슬래시 시작)와 상위 폴더 탈출(..)을 막는다
    CONSTRAINT rel_path_is_relative
        CHECK (rel_path !~ '^([A-Za-z]:|[\\/])' AND rel_path !~ '(^|[\\/])\.\.([\\/]|$)')
);

-- 제품별 이력 조회 (같은 제품의 재검사 이력)
CREATE INDEX inspections_product_idx ON inspections (product_id, started_at DESC);
-- 기간별 조회, 4단계 데이터 내보내기
CREATE INDEX inspections_started_idx ON inspections (started_at);
-- 아직 사람이 확정하지 않은 검사만 빠르게 찾기
CREATE INDEX inspections_pending_idx ON inspections (started_at) WHERE human_result IS NULL;

-- 임시 불량 유형 (현장 확인 후 수정)
INSERT INTO defect_types (code, name_ko) VALUES
    ('sticker_missing', '스티커 없음'),
    ('sticker_position', '스티커 위치 불량'),
    ('solder', '납땜 불량'),
    ('screw_missing', '나사 없음'),
    ('other', '기타');

INSERT INTO schema_version (version, description) VALUES (1, '초기 구조');

COMMIT;
