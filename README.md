# vision-inspection

단자대(터미널 블록) 모듈의 외관 검사 프로그램입니다.
카메라로 제품 5면(앞, 뒤, 왼쪽, 오른쪽, 위)을 동시에 찍고, AI가 정상/불량을 판정한 뒤, 사람이 최종 확인해서 기록합니다.

> 개발 방향과 요구사항은 [docs/requirements.md](docs/requirements.md), 개발 규칙은 [CLAUDE.md](CLAUDE.md)에 있습니다.

## 현재 상태

| 단계 | 내용 | 상태 |
|---|---|---|
| 1 | 카메라 1대 촬영, 표시, 저장 | 구현됨 |
| 2 | 카메라 5대(IP, USB 혼합), OK/NG와 불량 유형 기록 (파일 + DB) | 구현됨 |
| 3 | 학습용 데이터셋 정리 | 스크립트 구현됨 (현장 사진 수집 대기) |
| 4 | AI 판정(학습, ONNX 변환, 임계값, 화면 연결) | 구현됨 (현장 사진으로 학습 대기) |
| 5 | 불량 유형 자동 분류 | 예정 |
| 6 | 제품 감지 자동 촬영, 배포 | 예정 |

실제 카메라로는 아직 시험하지 못했습니다. 카메라와 검사대가 준비되면 현장에서 확인합니다.

## 검사 한 번의 흐름

```
제품 선택 → [검사 시작] → 5면 동시 촬영·저장 → AI 판정 → 사람이 OK/NG 확인 → 파일 + DB 기록
```

- 제품은 드롭다운에서 고르거나 직접 입력합니다. (데이터 수집 때는 제품명을 직접 입력)
- AI 모델이 없는 제품이나 면은 "AI 모델 없음"으로 표시되고, 사람이 판정합니다.
- NG는 불량 유형을 하나 이상 체크해야 기록됩니다.
- 한 면의 카메라가 끊겨도 나머지 면은 계속 동작합니다.

## 검사 화면

어두운 대시보드 모양입니다. 왼쪽 사이드바와 오른쪽 검사 영역으로 나뉩니다.

- **왼쪽 사이드바**: 제품 선택, `검사 시작`, 마지막 검사 결과, 오늘·이번 달 검사 도넛 차트(OK/NG 건수와 비율, AI와 사람이 다른 건수), 카메라 5대 연결 상태
- **큰 결과 배너**: 오른쪽 위에 `AI 판정 OK` / `AI 판정 NG`가 크게 나옵니다. 면 카드의 테두리 색(초록/빨강)과 점수로 어느 면이 문제인지 알 수 있습니다.
- **결함 위치 히트맵**: AI가 이상하다고 본 위치가 NG인 면의 사진 위에 붉게 표시됩니다. 왼쪽 `결함 위치 표시` 체크로 켜고 끕니다. NG인 면은 이상 위치를 겹친 사진(`<면>_heatmap.jpg`)이 촬영 폴더에 함께 저장되어, 나중에 왜 NG였는지 볼 수 있습니다. (학습용 데이터셋 정리에는 원본 사진만 쓰입니다)
- **실시간 미리보기**: 검사 전에도 5면 영상이 계속 나옵니다. 카메라 위치와 조명을 맞출 때 씁니다. 결과를 보여 주는 동안에는 멈추고, OK/NG를 기록하면 다시 시작됩니다.
- **최근 기록**: 오른쪽 아래 카드에 오늘 검사 기록이 나옵니다. AI와 사람이 다르면 `(AI NG)`처럼 표시됩니다.
- **키보드**: `F5` 검사 시작, `F6` OK, `F7` NG

### 검사 영역(ROI)과 위치 보정

- **검사 영역**: 사진 전체가 아니라 제품이 있는 부분만 AI가 보게 합니다. 배경이 바뀌거나 영역 밖에 무언가 있어도 판정이 흔들리지 않습니다. 영역 밖의 불량은 잡지 못하므로, 검사할 부분이 모두 들어가게 그려야 합니다.
- **위치 보정**: 제품이 놓이는 자리가 몇 픽셀씩 달라져도 기준 사진에 맞춰 상하좌우로 밀어서 맞춥니다. (회전과 크기 변화는 보정하지 않으므로 카메라와 제품 자리는 고정해야 합니다.) 실험에서 보정이 없으면 사진 크기의 2~3%만 어긋나도 정상 제품이 NG로 나왔지만, 보정을 쓰면 OK로 나왔습니다.
- 지정 방법 (개발 PC):

```powershell
python scripts\set_roi.py 제품A front      # 정상 사진 위에 마우스로 영역을 그리고 Enter, 위치 보정을 쓸지 y/n
python scripts\train_model.py 제품A front  # 다시 학습해야 적용됩니다
```

- 설정은 `configs/roi.local.yaml`에 면 이름별로 저장되고(Git에 올라가지 않음), 학습할 때 모델 폴더의 `roi.json`(과 위치 보정용 `reference.jpg`)에 함께 들어갑니다. 그래서 **학습할 때와 판정할 때 똑같이** 적용되고, 모델 폴더를 현장 PC로 복사하면 설정도 따라갑니다.
- 이상 위치(히트맵)는 위치 보정을 쓴 면은 보정한 사진 위에, 검사 영역을 쓴 면은 그 영역 안에 그려지고 영역 테두리가 얇은 선으로 보입니다.
- 설정하지 않은 면은 지금까지처럼 사진 전체를 봅니다. 영역을 바꾸면 그 면 모델을 다시 학습해야 합니다.

### 번호 스티커 칸 검사

이상 탐지 AI는 "전체 모양"을 보기 때문에 **번호 스티커 몇 개가 서로 바뀐 것**을 놓칠 수 있습니다. 그래서 스티커 줄을 칸(스티커 하나 = 칸 하나)으로 나눠, 칸마다 정상 기준 사진과 겹쳐 비교합니다. 글자를 읽지는 않고(OCR 없음), 번호가 바뀌었거나 스티커가 없으면 그 칸의 모양이 기준과 달라지는 점을 이용합니다. 조금 어긋난 것(칸 크기의 15~20%)은 같은 칸으로 인정합니다.

```powershell
python scripts\set_slots.py 제품A front   # 정상 사진 위에 스티커 줄을 드래그 -> 칸 수 입력 -> 합격 기준 자동 계산
```

- 결과는 모델 폴더의 `slots.json`과 `slots_reference.jpg`로 저장되고, 이 파일이 있는 면만 검사합니다. 다시 학습할 필요는 없습니다. (위치 보정을 쓰는 면은 먼저 학습해 두세요.)
- 한 칸이라도 기준과 다르면 그 면은 **NG**입니다. 다른 칸은 결과 사진에 빨간 네모로 표시되고(히트맵 켜짐일 때), 상태줄에 `번호 스티커 의심: 앞 아랫줄 9번` 처럼 나오며, `result.json`의 `ai_models`에 `slot_ng`로 기록됩니다.
- 합격 기준은 정상 사진들에서 나온 가장 낮은 닮은 정도보다 조금 낮게 자동으로 정합니다. 정상 사진이 많을수록 정확하고, 적으면 기준이 느슨하거나 엄격할 수 있습니다.
- 한계: 샘플 사진 한 장을 흔들어 본 시험에서는 번호 바뀜(닮은 정도 약 0.8)과 스티커 없음(약 0.3)이 정상(0.96 이상)과 구분됐지만, **실제 현장 사진으로는 아직 확인하지 못했습니다.** 카메라가 정해지면 정상 사진을 모아 다시 확인해야 합니다. 비슷하게 생긴 번호(예: 08과 09)는 닮은 정도가 높게 나올 수 있어 놓칠 가능성이 있습니다.

### 사진 품질 경고

조명이 나가거나 초점이 흐려진 사진을 AI에 넣으면 정상 제품도 NG로 나옵니다. 그래서 면마다 사진 품질을 먼저 확인합니다.

- **너무 어두움 / 너무 밝음 / 초점 흐림**이면 그 면 카드 아래에 노란 `⚠` 경고가 나옵니다. 실시간 미리보기에서도 같은 경고가 나오므로, 조명과 초점을 맞출 때 그대로 쓸 수 있습니다.
- 검사할 때는 문제가 있는 면을 **AI 판정에서 빼고** 위쪽 배너에 `촬영 품질 확인 필요`를 띄웁니다. 사람은 그대로 OK/NG를 기록할 수 있고, 어떤 면이 품질 문제였는지는 `result.json`의 `quality_issues`에 남습니다.
- 기준값은 카메라와 조명마다 다르므로 `configs/config.local.yaml`의 `quality` 항목에서 조정합니다. (`dark` 40, `bright` 220, `blur` 30이 기본값입니다.) 기본값은 샘플 사진으로 잡은 값이라, 실제 카메라가 오면 미리보기를 보며 다시 맞춰야 합니다.

### 사용법 탭

검사 화면 맨 오른쪽 **사용법** 탭에 검사 순서, 화면 설명, 카메라 고르기, 자주 겪는 문제, 단축키가 정리되어 있습니다. 현장 작업자가 이 문서를 보지 않고도 프로그램 안에서 확인할 수 있게 한 것입니다. 내용은 `src/vision_inspection/help_tab.py`에 있고, 기능이 바뀌면 함께 고칩니다.

### 이력 조회 탭

화면 위쪽의 `이력 조회` 탭에서 지난 검사를 찾아 볼 수 있습니다.

- 기간, 제품명(일부만 입력해도 됨), 결과(OK/NG), `AI와 다른 것만` 조건으로 찾고 `조회`를 누릅니다. 탭을 열 때마다 최신 기록으로 새로 조회됩니다.
- 표에는 검사 시각, 제품, AI 결과, 사람 결과, 불량 유형, 비고(카메라 오류)가 최근 순으로 나옵니다. 한 번에 최근 500건까지만 보여 줍니다.
- 한 건을 클릭하면 아래에 그때 찍은 5면 사진이 나오고, NG였던 면에는 이상 위치(히트맵)가 겹쳐 보입니다. 사진 위에 마우스를 올리면 면별 점수가 나옵니다.
- **불량 통계**: 조회한 결과에서 사람이 NG로 확인한 기록의 불량 유형별 건수가 표 위에 한 줄로 나옵니다. (많은 순서)
- **CSV 저장**: `CSV 저장` 버튼으로 지금 목록을 파일로 저장합니다. 엑셀에서 한글이 깨지지 않는 형식입니다.
- 이력은 이 PC의 촬영 폴더(`paths.data`)에서 읽습니다. 사진이 이 PC에 있기 때문입니다. 사내 DB에는 같은 기록이 텍스트로 저장되어 있지만 사진은 없습니다.
- 이력 탭을 보는 동안에는 카메라 미리보기가 쉽니다.

### 모델 탭과 모델 코드

- `모델` 탭에는 이 PC에 설치된 AI 모델(제품 x 면)이 모델 코드, 임계값, 크기, 만든 시각과 함께 나옵니다. 임계값 파일이 없는 모델은 "판정 불가"로 표시됩니다.
- **모델 코드**는 모델 파일에서 계산한 8자리 식별 코드입니다. 모델 파일이 바뀌면 코드도 바뀝니다.
- 검사 기록(`result.json`)에는 면마다 어떤 모델 코드와 임계값으로 판정했는지 남습니다. 모델을 교체한 뒤 불량률이 달라졌을 때 원인을 찾는 데 씁니다. 이력 탭에서 사진 위에 마우스를 올리면 그때의 점수, 임계값, 모델 코드가 나옵니다.
- 이 정보는 `result.json`에만 있고 DB 테이블에는 넣지 않았습니다.

### 임계값 조정 도우미 (모델 탭 아래쪽)

AI와 사람의 판정이 자주 다를 때, 임계값을 어떻게 바꾸면 좋을지 기록으로 계산해 줍니다.

- 제품을 고르고 `분석`을 누르면 최근 30일 기록으로 임계값 비율(x 0.6 ~ x 1.6)마다 **과검출**(AI는 NG, 사람은 OK)과 **미검출**(AI는 OK, 사람은 NG)이 몇 건인지 나옵니다. 사람이 최종 확인한 판정을 정답으로 봅니다.
- **추천**은 미검출 1건을 과검출 5건만큼 나쁘게 보고 합이 가장 작은 비율을 고릅니다. 불량이 밖으로 나가는 것이 더 나쁘지만, 미검출만 0으로 만들려고 임계값을 극단적으로 낮추면 정상 제품이 전부 NG가 되기 때문입니다.
- 원하는 줄을 고르고 `선택한 비율 적용`을 누르면(확인 창이 뜹니다) 그 제품의 **모든 면** 임계값이 기록 당시 값의 그 비율로 바뀝니다. 바꾸기 전 값은 `threshold.json.bak`으로 남고, 다음 검사부터 적용됩니다.
- 분석에는 사람 판정, 면별 점수, 기록 당시 임계값이 함께 있는 기록(모델 코드 기록 기능 이후의 검사)만 쓰입니다. 기록이 30건보다 적거나 OK/NG 한쪽만 있으면 경고가 나오니 참고용으로만 보세요.
- 한계: 사람의 판정은 제품 전체에 대한 것이라 어느 면이 문제였는지 알 수 없습니다. 그래서 한 제품의 모든 면에 같은 비율을 곱하는 방식만 지원합니다. 면마다 따로 조정하고 싶으면 `scripts/set_threshold.py`를 쓰세요.

## 두 종류의 PC

| | 개발 PC | 현장 검사 PC |
|---|---|---|
| 하는 일 | 코드 개발, 테스트, AI 학습, ONNX 변환 | 촬영, 화면, AI 판정(CPU), 기록 |
| GPU | 있음 (RTX 5060) | 없음 |
| 환경 파일 | `environment.dev.yml` | `environment.runtime.yml` |
| conda 환경 이름 | `vision-dev` | `vision-runtime` |
| PyTorch | 설치함 | **설치하지 않음** |

현장 PC는 학습 도구 없이 ONNX Runtime만으로 판정합니다. 학습한 모델 파일(`model.onnx`)만 개발 PC에서 현장 PC로 옮깁니다.

## 설치

### 현장 검사 PC

```powershell
git clone https://github.com/sHunjang/vision-inspection-soluwins.git
cd vision-inspection-soluwins
conda env create -f environment.runtime.yml
conda activate vision-runtime
```

### 개발 PC

```powershell
conda env create -f environment.dev.yml
conda activate vision-dev
```

(이 PC에는 `vision-dev`가 이미 있습니다.)

## 설정

설정 파일은 Git에 올라가지 않는 `configs/config.local.yaml` 하나입니다. 견본을 복사해서 값을 채웁니다.

```powershell
Copy-Item configs\config.example.yaml configs\config.local.yaml
```

| 항목 | 내용 |
|---|---|
| `cameras` | 면별 카메라. USB는 숫자(0, 1, ...), IP 카메라는 `rtsp://계정:비밀번호@IP:554/경로` |
| `paths.data` | 촬영 이미지를 저장할 폴더 (저장소 밖) |
| `paths.models` | 학습한 모델을 둘 폴더 (저장소 밖) |
| `paths.logs` | 로그 파일(`vision.log`)을 둘 폴더 (저장소 밖). 카메라·DB 오류 원인은 여기서 찾는다 |
| `products` | 제품 드롭다운 목록 |
| `defect_types` | NG일 때 고르는 불량 유형 |
| `database` | 사내 PostgreSQL 접속 정보 |

**카메라 계정, 비밀번호, IP, DB 비밀번호는 `config.local.yaml`에만 적고, 코드나 문서에는 적지 않습니다.**

이미지, 모델, 로그는 저장소 밖(`..\vision-data\`, `..\vision-models\`, `..\vision-logs\`)에 둡니다.

## 사용법

### 1. 처음 한 번: DB 테이블 만들기

```powershell
python scripts\setup_db.py
```

### 2. 검사 화면 실행

```powershell
python scripts\run_app.py
```

### 화면에서 카메라 고르기

왼쪽 사이드바의 **카메라 설정** 버튼을 누르면 이 PC에 연결된 카메라(산업용 USB3 카메라, USB 웹캠)를 찾아 면마다 고를 수 있습니다. 목록에 없는 IP 카메라(RTSP 주소)나 영상 파일은 칸에 직접 입력하고, 안 쓰는 면은 `(사용 안 함)`으로 둡니다. **저장**을 누르면 설정 파일(`config.local.yaml`)의 `cameras`가 바뀌고 바로 다시 연결합니다. 설정 파일을 직접 고칠 필요가 없지만, 저장하면 파일 안의 주석은 사라집니다. 산업용 카메라는 시리얼 번호로 저장되어 연결 순서가 바뀌어도 같은 면에 쓰입니다.

### 산업용 USB3 카메라 (Blackfly S 등) 쓰기

FLIR/Teledyne Blackfly S 같은 **USB3 Vision 카메라는 웹캠이 아니라서** `0`, `1` 같은 번호로는 열리지 않습니다. 설정에 `"usb3v:..."`로 적습니다.

```yaml
cameras:
  front: "usb3v:0"          # 연결된 산업용 카메라 중 첫 번째
  back: "usb3v:24521858"    # 시리얼 번호로 지정 (연결 순서가 바뀌어도 안전)
```

- 필요한 것: **Spinnaker SDK**(드라이버, 개발 PC와 현장 PC 모두)와 Python 라이브러리 `harvesters`(`pip install harvesters`). SDK가 설치한 GenTL 파일(`Spinnaker_GenTL_*.cti`)을 자동으로 찾고, 위치가 다르면 환경변수 `GENICAM_GENTL64_PATH`에 폴더를 적습니다.
- 카메라는 **USB 3.0 포트**에 꽂고, 프로그램을 실행하는 동안 **SpinView는 꺼 두세요.** (한 카메라를 두 프로그램이 동시에 열 수 없습니다.)
- 노출과 게인은 카메라의 자동(Continuous) 설정을 그대로 씁니다. 밝기를 고정하려면 SpinView에서 설정해 저장하는 방법이 있습니다.
- 사진이 새까맣게 나오면 렌즈 뚜껑, 조리개(렌즈의 조리개 링), 조명을 먼저 확인하세요.

### 3. 카메라만 따로 확인하고 싶을 때

```powershell
python scripts\capture_one.py   # 카메라 1대: 화면에 보여 주고 s 키로 저장, q 키로 종료
python scripts\capture_all.py   # 5면 동시 촬영: Enter마다 촬영하고 걸린 시간을 출력
```

### 카메라 없이 프로그램 시험하기

`docs`의 기판 샘플 사진으로 가짜 카메라 영상 5개를 만들어서 실제 카메라처럼 쓸 수 있습니다.

```powershell
python scripts\make_sample_media.py                              # 처음 한 번
python scripts\run_app.py configs\config.sample.local.yaml       # 시험용 설정으로 실행
```

- 시험 사진은 `..\vision-data\_sample_capture`에 따로 저장되어 진짜 데이터와 섞이지 않습니다.
- 영상은 끝에 닿으면 처음으로 돌아가므로 `검사 시작`을 몇 번이든 누를 수 있습니다.
- 제품 `poc`를 고르면 앞면에 시험용 AI 모델이 적용됩니다. 다른 제품은 "AI 모델 없음"으로 나옵니다.

앞면에 검은 얼룩이 있는 **불량 샘플**로도 시험할 수 있습니다. 제품 `poc`를 고르면 앞면이 빨간 테두리(NG)로 나옵니다.

```powershell
python scripts\run_app.py configs\config.sample_defect.local.yaml
```

AI가 NG라고 했는데 사람이 OK를 누르면 "AI는 NG, 사람은 OK: 다르게 기록됨"이 표시되고 기록에 둘 다 남습니다.

### 4. DB에 못 올린 기록 다시 올리기

DB 서버가 끊겨 있었다면 기록은 파일(`result.json`)에만 남습니다. 서버가 돌아온 뒤:

```powershell
python scripts\upload_pending.py
```

이미 올린 기록은 건너뛰므로 여러 번 실행해도 됩니다.

## exe로 묶기 (현장 PC에 설치용)

학습 도구가 들어 있는 `vision-dev` 말고, PyTorch 없는 깨끗한 환경에서 묶어야 크기가 작습니다. (약 320MB)

```powershell
conda activate vision-runtime
pip install pyinstaller
python scripts\build_exe.py
```

결과는 `dist\vision-inspection\` 폴더입니다. 이 폴더를 현장 PC에 통째로 복사하면 됩니다.

- 실행 파일은 `vision-inspection.exe` 입니다. 설정은 exe와 같은 폴더의 `configs\config.local.yaml` 입니다. (`config.example.yaml`을 복사해서 채웁니다)
- 설정 안의 `../vision-data`, `../vision-models`, `../vision-logs` 는 exe 폴더 기준이라, exe 폴더와 같은 위치(옆)에 만들어집니다.
- 모델은 개발 PC의 `vision-models` 폴더를 exe 폴더 옆에 복사하면 됩니다.
- 시험: `vision-inspection.exe configs\config.sample.local.yaml` 처럼 설정 파일을 뒤에 붙이면 그 설정으로 실행합니다.
- `dist/`, `build/` 는 Git에 올리지 않습니다.

## AI 모델 만들기 (개발 PC)

```powershell
conda activate vision-dev

# 1. 촬영 사진을 학습용 폴더로 정리 (OK는 normal, NG는 abnormal\불량유형)
python scripts\prepare_dataset.py

# 2. 제품 하나, 면 하나의 모델 학습 + ONNX 변환
python scripts\train_model.py 제품A front

# 3. 임계값 정하기 (불량 사진이 있으면 정상과 불량 점수를 비교해서 정함)
python scripts\set_threshold.py 제품A front
```

결과는 `..\vision-models\제품A\front\`의 `model.onnx`와 `threshold.json`입니다.
**현장 PC로는 이 폴더(`..\vision-models\`)를 통째로 복사**하면 됩니다.

- 모델은 제품 × 면 단위입니다. 제품이 3종이면 최대 15개입니다.
- 학습은 정상 사진만 있으면 됩니다. 불량 사진은 임계값을 정할 때 필요합니다.
- 정상 사진은 면마다 수십 장 이상 모으는 것을 권장하며, 실제 필요한 장수는 현장에서 확인해야 합니다.
- 한글 제품명도 쓸 수 있지만, 영문으로 정하면 폴더 문제가 적습니다.

### 알려진 한계

- 이상 탐지 방식은 "전체 모양이 평소와 다른가"를 봅니다. **스티커 번호 순서 뒤바뀜** 같은 작은 차이는 놓칠 수 있어서, 실제 사진으로 확인하기 전에는 잡는다고 가정하지 않습니다.
- 검사 시간 목표는 한 제품에 약 3초입니다. 개발 PC에서 한 면의 AI 판정은 약 0.013초로 재 보았지만, 5면 촬영 시간과 현장 PC에서의 속도는 아직 모릅니다.
- 카메라 위치, 조명, 제품 놓는 자리가 달라지면 AI 성능이 떨어집니다. 검사대를 고정하는 것이 중요합니다.

## 폴더 구조

```
vision-inspection/
├─ configs/
│  └─ config.example.yaml     설정 견본 (실제 값은 config.local.yaml, Git 제외)
├─ docs/
│  └─ requirements.md         요구사항
├─ scripts/                   실행하는 파일들
│  ├─ run_app.py                검사 화면
│  ├─ build_exe.py              exe로 묶기
│  ├─ setup_db.py               DB 테이블 만들기
│  ├─ upload_pending.py         못 올린 기록 다시 올리기
│  ├─ capture_one.py            카메라 1대 확인
│  ├─ capture_all.py            5면 촬영 확인
│  ├─ make_sample_media.py      카메라 없이 시험하는 가짜 영상 만들기
│  ├─ prepare_dataset.py        데이터셋 정리
│  ├─ train_model.py            학습과 ONNX 변환
│  ├─ set_threshold.py          임계값 정하기
│  ├─ set_roi.py                검사 영역을 마우스로 지정
│  └─ set_slots.py              번호 스티커 줄 지정과 기준 만들기
├─ src/vision_inspection/     프로그램 본체
│  ├─ camera.py                 카메라 1대: 최신 프레임 읽기, 저장
│  ├─ multi_camera.py           5면 동시 촬영, 장애 대응
│  ├─ window.py                 검사 화면 (화면만 다룸)
│  ├─ history.py                지난 기록 찾기
│  ├─ history_tab.py            이력 조회 탭
│  ├─ records.py                result.json 기록
│  ├─ db.py                     PostgreSQL 기록
│  ├─ dataset.py                데이터셋 정리
│  ├─ train.py                  학습, ONNX 변환 (개발 PC 전용)
│  ├─ judge.py                  ONNX 판정 (현장 PC)
│  ├─ model_list.py             설치된 모델 목록
│  ├─ model_tab.py              모델 탭, 임계값 조정 도우미 화면
│  ├─ tuning.py                 임계값을 바꾸면 달라질 결과 계산
│  ├─ heatmap.py                이상 위치를 사진 위에 겹쳐 그리기
│  ├─ quality.py                사진 밝기·초점 검사
│  ├─ preprocess.py             검사 영역 자르기, 위치 보정
│  ├─ slots.py                  번호 스티커 칸 비교
│  ├─ help_tab.py               사용법 탭
│  ├─ camera_scan.py            연결된 카메라 찾기
│  ├─ camera_dialog.py          면별 카메라 고르는 창
│  ├─ industrial_camera.py      산업용 USB3 카메라 읽기
│  ├─ logs.py                   로그를 화면과 파일에 남기기
│  └─ config.py                 설정 읽기
└─ tests/                     pytest 테스트
```

## 개발

```powershell
conda activate vision-dev
ruff check src tests scripts   # 코드 검사
pytest                         # 테스트 (카메라 없이 샘플 영상으로 실행됨)
```

- Git Flow를 씁니다. `main`(배포), `develop`(개발), `feature/*`(과제 하나당 하나).
- `main`과 `develop`에는 직접 커밋하지 않고, `feature/*`에서 작업한 뒤 병합합니다.
- 커밋 메시지는 `타입: 한 줄 설명` (타입: feat, fix, docs, test, refactor, chore).
- DB 테스트는 `configs/config.local.yaml`의 DB에 접속할 수 있을 때만 실행되고, 아니면 건너뜁니다.
