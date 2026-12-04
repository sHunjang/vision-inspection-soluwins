# 배포와 되돌리기

검사 PC 에 프로그램을 설치하고, 문제가 생기면 이전 버전으로 되돌리는 방법이다.
(개발 PC 에서 만든 실행 파일 폴더를 zip 으로 묶어 옮긴다. 검사 PC 에 파이썬이나 conda 는 필요 없다.)

## 1. 개발 PC 에서 만들기

```powershell
conda activate vision-dev
python scripts\build_exe.py          # dist\vision-inspection 폴더 생성
python scripts\package_release.py    # dist\vision-inspection-<버전>.zip 생성
```

## 2. 검사 PC 에 설치하기

zip 을 USB 로 옮겨 압축을 풀고, 풀린 폴더에서 PowerShell 을 연다.

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

- 설치 위치: `C:\vision-inspection` (`-InstallRoot D:\vision` 으로 바꿀 수 있다)
- 프로그램은 `app\<버전>\` 에 버전마다 따로 설치된다. 이전 버전을 덮어쓰지 않는다.
- 설정 파일 `configs\config.local.yaml` 은 처음 한 번만 예시에서 만들고, 이후 업데이트에서는 건드리지 않는다. 처음 설치 후 카메라와 DB 값을 채운다.
- 로그인할 때 자동으로 실행되도록 작업 스케줄러에 `VisionInspection` 이 등록된다. (`-NoTask` 로 생략 가능)
- 이미지와 로그는 설정 파일에 적은 경로에 저장되며 설치와 업데이트가 건드리지 않는다.

## 3. 업데이트와 되돌리기

새 버전 zip 을 같은 방법으로 설치하면 새 버전이 자동 실행으로 바뀐다. 이전 버전은 그대로 남아 있다.

```powershell
.\install.ps1 -ListVersions          # 설치된 버전 보기
.\install.ps1 -Activate 0.1.0        # 0.1.0 으로 되돌리기 (다음 로그인부터 적용)
```

## 4. 설치 확인

`C:\vision-inspection\app\<버전>\vision-inspection.exe --config C:\vision-inspection\configs\config.local.yaml --selftest`
를 실행하면 라이브러리를 점검하고 3초 뒤 스스로 종료한다. 로그는 설정의 `logging.dir` 에 남는다.

## 5. 알려진 한계 (현장 확인 필요)

- 깨끗한 PC(파이썬 없음)에서의 실행은 아직 확인하지 않았다.
- 오프라인 설치는 zip 하나로 되지만, Windows 에 Visual C++ 재배포 패키지가 없으면 실행되지 않을 수 있다.
- 자동 실행은 "로그인할 때" 방식이다. 부팅 직후 무로그인 실행이 필요하면 별도 설정이 필요하다.
