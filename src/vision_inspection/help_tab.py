"""'사용법' 탭: 프로그램 쓰는 순서와 자주 겪는 문제를 화면 안에서 보여 준다. (글만 있는 화면)"""
from __future__ import annotations

from PySide6.QtWidgets import QTextBrowser, QVBoxLayout, QWidget

HELP_HTML = """
<style>
h2 { color: #93c5fd; margin-top: 22px; }
h3 { color: #e6e9ef; margin-bottom: 2px; }
td { padding: 3px 14px 3px 0; vertical-align: top; }
.dim { color: #9aa5b1; }
.key { color: #fbbf24; }
</style>

<h2>1. 검사하는 순서</h2>
<ol>
<li><b>카메라 확인</b> — 검사 탭에서 5면(앞, 뒤, 왼쪽, 오른쪽, 위)의 영상이 나오는지 봅니다.
    영상 아래에 노란 경고(<span class="key">어두움 / 너무 밝음 / 초점 흐림</span>)가 뜨면
    조명과 초점을 먼저 맞추세요.</li>
<li><b>제품 고르기</b> — 왼쪽 위 칸에서 목록의 제품을 고르거나, 데이터 수집이면 제품 이름을 직접 입력합니다.
    고른 제품에 따라 쓰는 AI 모델이 정해집니다.</li>
<li><b>검사 시작</b> (<span class="key">F5</span>) — 5면을 한꺼번에 촬영하고 AI가 판정합니다.
    제품 하나에 약 3초를 목표로 합니다.</li>
<li><b>결과 확인</b> — 위쪽 띠에 AI의 전체 판정(OK/NG)이 나오고, 면마다 테두리 색과 점수가 보입니다.
    NG인 면에는 이상하다고 본 위치가 <span class="key">붉게 표시</span>됩니다.</li>
<li><b>사람이 최종 판정</b> — <span class="key">OK (F6)</span> 또는 <span class="key">NG (F7)</span>을 누릅니다.
    NG는 아래 <b>불량 유형</b>을 하나 이상 체크해야 기록됩니다. AI와 사람의 판정이 달라도
    둘 다 기록되고, 최종 결과는 사람의 판정입니다.</li>
</ol>

<h2>2. 화면 설명</h2>
<table>
<tr><td><b>제품 칸</b></td><td>목록에서 고르거나 직접 입력</td></tr>
<tr><td><b>결함 위치 표시</b></td><td>NG인 면에 이상 위치(히트맵)를 겹쳐 보여 줍니다. 끄면 원래 사진만 보입니다.</td></tr>
<tr><td><b>카메라 설정</b></td><td>이 PC에 연결된 카메라를 찾아 면마다 고릅니다. (아래 3번)</td></tr>
<tr><td><b>오늘 / 이번 달 검사</b></td><td>사람이 최종 판정한 OK, NG 건수</td></tr>
<tr><td><b>카메라 상태</b></td><td>면별 연결 여부 (초록=연결됨, 빨강=끊김)</td></tr>
<tr><td><b>이력 조회 탭</b></td><td>지난 검사 기록을 날짜, 제품, 결과로 찾고 사진을 확인합니다. CSV로 저장할 수 있습니다.</td></tr>
<tr><td><b>모델 탭</b></td><td>설치된 AI 모델 목록과 임계값 조정 도우미</td></tr>
</table>

<h2>3. 카메라 고르기</h2>
<p>사이드바의 <b>카메라 설정</b>을 누르면 연결된 카메라를 찾아 면마다 드롭다운으로 고를 수 있습니다.</p>
<ul>
<li>산업용 USB3 카메라(Blackfly S 등), 일반 USB 웹캠, 같은 네트워크의 <b>IP 카메라</b>가
    목록에 나옵니다. IP 카메라는 <span class="key">192.168.1.41</span>, 산업용 카메라는 <span class="key">usb3v:0</span> 처럼 보입니다.</li>
<li>목록에 없는 IP 카메라는 칸에 <span class="key">192.168.1.41</span> 처럼 <b>IP 주소만</b> 입력하면 됩니다.
    (주소는 카메라의 고해상도 영상으로 자동 연결됩니다. 다른 형식의 RTSP 주소도 직접 입력할 수 있습니다.)</li>
<li>쓰지 않는 면은 <b>(사용 안 함)</b>으로 둡니다. <b>저장</b>하면 바로 다시 연결합니다.</li>
</ul>

<h2>4. 불량 유형을 고르는 기준</h2>
<p>불량 유형은 나중에 AI가 유형까지 구분하도록 가르치는 <b>학습 데이터</b>가 됩니다.
같은 불량은 항상 같은 유형으로 체크해 주세요. 여러 개가 겹치면 모두 체크해도 됩니다.
애매하면 <b>기타</b>로 두고 이력에서 나중에 확인합니다.</p>

<h2>5. 자주 겪는 문제</h2>
<h3>카메라 영상이 안 나와요</h3>
<ul>
<li>산업용 카메라는 <b>SpinView 같은 다른 프로그램을 꺼야</b> 합니다. 한 카메라를 두 프로그램이 같이 못 씁니다.</li>
<li>USB 3.0(파란색) 포트에 꽂았는지, 케이블이 빠지지 않았는지 확인하세요.</li>
<li>프로그램을 강제로 껐다면 카메라가 굳을 수 있습니다. 다시 켜면 자동으로 초기화하며 6~7초 걸립니다.
    그래도 안 되면 USB 케이블을 뺐다 꽂으세요.</li>
<li>한 면만 안 나와도 나머지 면은 정상 동작합니다. 끊긴 면은 자동으로 다시 연결을 시도합니다.</li>
<li>사진이 새까마면 렌즈 뚜껑, 조리개, 조명을 확인하세요.</li>
</ul>
<h3>“AI 모델 없음”이라고 나와요</h3>
<ul><li>고른 제품의 면별 모델이 설치되지 않은 것입니다. 모델 탭에서 설치된 모델을 확인하세요.
    모델이 없는 면은 사람이 직접 판정하며, 기록은 그대로 남습니다.</li></ul>
<h3>“촬영 품질 확인 필요”라고 나와요</h3>
<ul><li>너무 어둡거나 흐린 사진은 AI 판정에서 제외됩니다. 조명과 초점을 고친 뒤 다시 검사하세요.</li></ul>
<h3>“DB 저장 실패”라고 나와요</h3>
<ul><li>사내 DB 서버에 연결하지 못한 것입니다. 기록은 파일로 안전하게 저장되어 있고,
    연결이 되면 다시 올릴 수 있습니다. 검사는 계속해도 됩니다.</li></ul>

<h2>6. 단축키</h2>
<table>
<tr><td><span class="key">F5</span></td><td>검사 시작</td></tr>
<tr><td><span class="key">F6</span></td><td>사람 판정 OK</td></tr>
<tr><td><span class="key">F7</span></td><td>사람 판정 NG</td></tr>
</table>

<p class="dim">기록은 <b>사람의 최종 판정</b>을 기준으로 저장되며, 이미지와 결과는 검사할 때마다 날짜·시간 폴더에 남습니다.</p>
"""


class HelpTab(QWidget):
    """읽기 전용 사용법 화면."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("root")
        view = QTextBrowser()
        view.setOpenExternalLinks(False)
        view.setStyleSheet(
            "QTextBrowser { background: #14171c; border: 1px solid #232831; border-radius: 12px;"
            " padding: 14px 22px; font-size: 11pt; }")
        view.setHtml(HELP_HTML)
        self.view = view
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.addWidget(view)
