-- 002_roles.sql : 프로그램 전용 DB 계정과 권한
-- 실행 방법(관리자 계정으로, 비밀번호는 명령줄 변수로 전달. 파일에 적지 않는다):
--   psql -d vision -v app_password="'여기에_비밀번호'" -f 002_roles.sql
--
-- 원칙: 프로그램은 postgres(슈퍼유저)로 접속하지 않는다.
--       필요한 표에 읽기, 추가, 수정만 허용하고 삭제(DELETE), 구조 변경(DROP 등)은 허용하지 않는다.

DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'vision_app') THEN
        CREATE ROLE vision_app LOGIN;
    END IF;
END
$$;

ALTER ROLE vision_app PASSWORD :app_password;

-- 모든 사용자에게 열려 있는 기본 권한을 닫고, 필요한 것만 연다
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO vision_app;

GRANT SELECT, INSERT, UPDATE ON inspections, images TO vision_app;
GRANT SELECT ON defect_types, schema_version TO vision_app;
