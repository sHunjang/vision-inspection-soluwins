# 개발 규칙

## 1. 브랜치 구조

| 브랜치 | 역할 | 직접 커밋 |
|---|---|---|
| `main` | 현장에 배포된 완성품. 태그(v0.1.0 등)가 붙는다 | 금지 |
| `develop` | 개발 중인 코드가 모이는 곳 | 금지 (병합만) |
| `feature/*` | 과제 하나를 하기 위한 작업용 브랜치 | 허용 |
| `release/*` | 배포 직전 점검용 | 버전 수정, 버그 수정만 |
| `hotfix/*` | 현장 긴급 수정 (main에서 분기) | 허용 |

### 브랜치 이름 규칙
`종류/단계-내용` 형태, 영문 소문자와 하이픈만 사용한다.

- `feature/capture-save-image`
- `feature/ui-main-window`
- `hotfix/camera-reconnect`
- `release/v0.1.0`

## 2. 작업 흐름 (feature)

```powershell
git switch develop
git pull
git switch -c feature/작업이름
# ... 작업 ...
git status
git add .
git commit -m "feat: 설명"
git push -u origin feature/작업이름
git switch develop
git merge --no-ff feature/작업이름 -m "merge: feature/작업이름"
git push
git branch -d feature/작업이름
git push origin --delete feature/작업이름
```

## 3. 커밋 메시지 규칙

형식: `타입: 한 줄 설명` (한글, 50자 이내, 마침표 없음)

| 타입 | 용도 |
|---|---|
| `feat` | 새 기능 |
| `fix` | 버그 수정 |
| `docs` | 문서 |
| `test` | 테스트 코드 |
| `refactor` | 동작 변경 없는 구조 개선 |
| `chore` | 설정, 환경, 빌드 등 잡일 |

좋은 예: `feat: 카메라 5대 순차 촬영 기능 추가`
나쁜 예: `수정`, `asdf`, `최종`, `최종2`

## 4. 지켜야 할 것

- 커밋 전에 `git status`로 올라갈 파일을 확인한다.
- 이미지, 모델, DB, 로그, 비밀번호는 절대 커밋하지 않는다. (`.gitignore` 확인)
- 한 커밋에는 한 가지 일만 담는다.
- 동작하지 않는 코드는 develop에 병합하지 않는다.
- 실제 설정(`config.local.yaml`)은 올리지 않고, 예시(`config.example.yaml`)만 올린다.

## 5. 폴더 구조 규칙

| 위치 | 용도 |
|---|---|
| `src/vision_inspection/` | 프로그램 코드 |
| `configs/` | 설정 예시 파일 |
| `tests/` | 테스트 코드 |
| `docs/` | 문서 |
| `scripts/` | 보조 스크립트 (환경 확인 등) |
| `..\vision-data\` | 이미지 데이터 (저장소 밖) |
| `..\vision-models\` | 모델 파일 (저장소 밖) |
| `..\vision-logs\` | 로그 (저장소 밖) |

## 6. 환경

| 환경 | 용도 | 정의 파일 |
|---|---|---|
| `vision-dev` | 개발, 테스트, 변환 | `environment.dev.yml` |
| `vision-run` | 서버 PC 배포용 최소 구성 | `environment.runtime.yml` |

- PyTorch 설치 (5단계에서 vision-dev에): `pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128`
- RTX 5060은 CUDA 12.8 이상 빌드가 필요하다.