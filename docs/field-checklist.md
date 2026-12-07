# 현장 투입 점검표 (v0.1.0)

서버 PC(검사 PC)에 처음 설치하고 첫 검사를 하기까지의 순서입니다. 위에서 아래로 하나씩 확인합니다.
**v0.1.0 은 실제 카메라와 실제 DB 서버로는 아직 시험하지 못했습니다.** 이 점검표가 그 첫 시험입니다. 문제가 나오면 출력된 문구와 로그를 그대로 알려 주세요.

## 1. DB 서버 준비 (사내 DB 서버 PC, 한 번만)

- [ ] PostgreSQL 16 이 실행 중이고, 검사 PC 에서 접속할 수 있다 (방화벽 5432, `pg_hba.conf` 에 검사 PC 주소 허용)
- [ ] DB `vision` 을 만들고 관리자 계정으로 `src\vision_inspection\storage\sql\001_init.sql` 을 실행했다
- [ ] 관리자 계정으로 `002_roles.sql` 을 실행했다 (프로그램 전용 계정 `vision_app` 생성. 비밀번호는 명령줄로 전달하고 파일에 적지 않는다)
- [ ] 다른 PC 에서 `psql -h 서버주소 -U vision_app -d vision` 으로 접속된다

## 2. 검사 PC 설치

- [ ] conda 환경 `vision-run` 을 만들었다 (`conda env create -f environment.runtime.yml`)
- [ ] 이미지 폴더를 **C 드라이브가 아닌 D 또는 E 드라이브**에 둘 위치를 정했다 (여유 용량 확인)
- [ ] PostgreSQL 클라이언트(`pg_dump`)가 설치되어 있다 (USB 백업의 DB 덤프용. 없으면 DB 백업만 건너뛴다)
- [ ] `configs\config.example.yaml` 을 `configs\config.local.yaml` 로 복사하고 실제 값을 채웠다
  - `camera`: IP 카메라면 `mode: rtsp` + 주소, 계정, 경로 / USB 카메라면 `mode: usb` + `usb_devices` / 섞어 쓰면 `mode: mixed` + `faces`(면마다 `type: rtsp` 또는 `usb`)
  - 화면 맨 위에 주황색 **'샘플 영상 사용 중'** 줄이 보이면 실제 카메라가 아니다. 수집을 시작하지 말고 설정을 고친다
  - `database`: 서버 주소, 계정 `vision_app`, 비밀번호, `sslmode` (사내망이면 `prefer` 이상 권장)
  - `storage`: `image_root`, `outbox_dir` (같은 D 또는 E 드라이브)
  - `usb.path`: USB 드라이브 문자 (사용하지 않으면 비워 둔다)
- [ ] `ai` 항목은 비워 둔다 (v0.1 은 데이터 수집용이다. 모델이 생기면 `ai.model_dir` 에 폴더를 적는다)
- [ ] `config.local.yaml` 은 Git 에 올라가지 않는다 (올리지 않는다)

## 3. 카메라 확인

- [ ] IP 카메라: `python scripts\check_cameras.py --seconds 10 --out ..\vision-data\camera-check` 에서 5대가 모두 `[OK]` 이고 초당 프레임 수가 정상이다
- [ ] 저장된 사진 5장이 의도한 면(위치)과 맞다
- [ ] USB 카메라: `python scripts\check_cameras.py --scan-usb --out ..\vision-data\usb-scan` 으로 장치 번호를 찾고, 사진을 보고 면 번호와 맞춰 `usb_devices` 에 적었다
- [ ] 카메라 케이블 하나를 뽑으면 해당 면만 '끊김'으로 보이고, 다시 꽂으면 복구된다

## 4. 첫 실행

실행: `python -m vision_inspection` (다른 설정 파일은 `--config 경로`)

- [ ] 창 제목에 `v0.1.0` 이 보이고, 하단 카메라 점 5개가 모두 초록이다
- [ ] 하단 DB 가 '연결됨' 이 된다 (처음에는 '확인 전' 이다가 첫 기록을 보낸 뒤 바뀐다)
- [ ] 제품 ID 를 입력하고 Space 로 촬영 → 5면 이미지가 보인다 → Enter 로 OK 확정
- [ ] 이미지 폴더(`image_root`)에 `날짜\제품ID\검사ID앞8자리\f1~f5.jpg` 가 생겼다
- [ ] 이력 탭(F2)에서 방금 검사가 보이고 이미지가 열린다
- [ ] NG 확정(N → 1~5 → Enter) 후 이력에서 불량 유형이 보인다
- [ ] 일부러 서버 네트워크를 끊고 검사해도 계속 되고, 하단 '대기 N건' 이 늘었다가 연결을 복구하면 0건이 된다
- [ ] 상태 탭(F3)의 '최근 경고, 오류' 에 이해할 수 없는 오류가 없다

## 5. USB (사용하는 경우)

- [ ] 상태 탭에서 USB 가 '연결됨' 으로 보인다
- [ ] `백업 실행` 이 끝나고 `USB:\vision-backup\` 에 `images`, `outbox`, `db` 가 생겼다
- [ ] `내보내기` 로 오늘 기간을 내보내면 `USB:\vision-export\날짜_날짜\manifest.csv` 가 생기고 엑셀에서 한글이 정상으로 보인다

## 6. 운영 중 확인할 것

- 하단 디스크 여유가 노랑이면 정리 또는 이동을 준비한다. 1 GB 미만이면 촬영이 막힌다.
- 하단 '대기' 가 빨강이면 DB 연결을 확인한다. '보관 N건' 이 생기면 DB 가 거부한 기록이므로 알려 준다 (`outbox\_failed` 폴더와 `.reason.txt`).
- 로그는 설정한 `logging.dir` 에 날짜별로 남고 30일 후 자동 삭제된다.
- USB 백업의 DB 덤프 파일은 자동으로 지워지지 않는다. 오래된 것은 직접 정리한다.
- 프로그램을 닫을 때 대기열에 남은 기록은 다음 실행 때 이어서 전송된다.
