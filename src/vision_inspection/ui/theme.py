"""화면의 색, 글꼴, 스타일시트를 한곳에서 정의한다. (docs/design/ui-wireframe.md 5장)

원칙: 평평한 단색, 무채색 위주. 색은 의미가 있는 곳(OK/NG/경고/선택)에만 쓴다.
색을 코드 곳곳에 흩뿌리지 않고 여기의 PALETTE 만 참조한다.
"""

from __future__ import annotations

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QWidget

PALETTE: dict[str, str] = {
    "bg": "#1E2024",  # 창 배경
    "panel": "#272A30",  # 패널
    "video": "#15171A",  # 영상 칸 배경 (가장 어둡게)
    "border": "#3A3E46",  # 1px 경계선
    "text": "#D9DCE1",
    "muted": "#8C929C",  # 라벨, 설명
    "disabled": "#5B606A",
    "accent": "#4C8DD6",  # 선택, 포커스 (포인트 색 1개)
    "accent_dim": "#2B4663",  # 선택된 행 배경
    "ok": "#3FAE5A",
    "ng": "#E5484D",
    "ng_dim": "#4A2326",  # 선택된 불량 유형 배경
    "warn": "#E0A526",
}

FONT_FAMILY = "Malgun Gothic"  # 시스템 기본 한글 글꼴
MONO_FAMILY = "Consolas"  # 숫자, ID 는 고정폭
RESULT_FONT_PT = 26  # 판정 결과 글자 크기 (팔 길이에서도 읽히게)


def color(name: str) -> QColor:
    """팔레트 이름으로 QColor 를 얻는다."""
    return QColor(PALETTE[name])


def set_level(widget: QWidget, level: str) -> None:
    """위젯의 상태 표시(level 속성)를 바꾸고 스타일을 다시 적용한다. level: '', 'ok', 'warn', 'error', 'muted'."""
    if widget.property("level") == level:
        return
    widget.setProperty("level", level)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def build_stylesheet() -> str:
    """애플리케이션 전체 스타일시트를 만든다."""
    p = PALETTE
    return f"""
QWidget {{ background: {p['bg']}; color: {p['text']}; font-family: "{FONT_FAMILY}"; font-size: 10pt; }}
QToolTip {{ background: {p['panel']}; color: {p['text']}; border: 1px solid {p['border']}; }}

QFrame#panel {{ background: {p['panel']}; border: 1px solid {p['border']}; border-radius: 2px; }}
QFrame#panel QLabel {{ background: transparent; }}  /* QWidget 전체가 아니라 QLabel 만: 더 넓게 잡으면 버튼 배경 규칙을 덮어쓴다 */
QFrame#topBar, QFrame#statusBar, QFrame#actionBar {{ background: {p['panel']}; border: none; }}
QFrame#topBar {{ border-bottom: 1px solid {p['border']}; }}
QFrame#statusBar, QFrame#actionBar {{ border-top: 1px solid {p['border']}; }}
QFrame#topBar QLabel, QFrame#statusBar QLabel, QFrame#actionBar QLabel {{ background: transparent; }}

QLabel {{ background: transparent; }}
QLabel#banner {{ background: {p['warn']}; color: #1A1A1A; font-weight: bold; padding: 6px 16px; }}
QLabel[role="muted"] {{ color: {p['muted']}; font-size: 9pt; }}
QLabel[role="mono"] {{ font-family: "{MONO_FAMILY}"; }}
QLabel[emphasis="true"] {{ font-size: 14pt; }}
QLabel[role="heading"] {{ color: {p['muted']}; font-size: 9pt; }}
QLabel#result {{ font-size: {RESULT_FONT_PT}pt; font-weight: bold; }}
QLabel[level="ok"] {{ color: {p['ok']}; }}
QLabel[level="warn"] {{ color: {p['warn']}; }}
QLabel[level="error"] {{ color: {p['ng']}; }}
QLabel[level="accent"] {{ color: {p['accent']}; }}
QLabel[level="muted"] {{ color: {p['muted']}; }}

QLabel#summary {{ font-size: 13pt; font-weight: bold; padding: 12px 20px; background: {p['panel']}; border-bottom: 1px solid {p['border']}; border-left: 4px solid {p['border']}; }}
QLabel#summary[level="ok"] {{ border-left-color: {p['ok']}; }}
QLabel#summary[level="warn"] {{ border-left-color: {p['warn']}; }}
QLabel#summary[level="error"] {{ border-left-color: {p['ng']}; }}
QLabel#message {{ padding: 6px 12px; border-bottom: 1px solid {p['border']}; background: {p['panel']}; }}
QLabel#message[level="warn"] {{ border-left: 3px solid {p['warn']}; }}
QLabel#message[level="error"] {{ border-left: 3px solid {p['ng']}; }}
QLabel#message[level="ok"] {{ border-left: 3px solid {p['ok']}; }}
QLabel#message[level="muted"] {{ border-left: 3px solid {p['border']}; color: {p['text']}; }}

QLineEdit {{ background: {p['video']}; border: 1px solid {p['border']}; border-radius: 2px;
            padding: 5px 8px; font-family: "{MONO_FAMILY}"; font-size: 14pt; selection-background-color: {p['accent_dim']}; }}
QLineEdit[compact="true"] {{ font-family: "{FONT_FAMILY}"; font-size: 10pt; padding: 6px 8px; }}
QLineEdit:focus {{ border-color: {p['accent']}; }}
QLineEdit:disabled {{ color: {p['muted']}; background: {p['panel']}; }}

QPushButton {{ background: transparent; border: 1px solid {p['border']}; border-radius: 2px; padding: 0; min-height: 40px; }}
QPushButton:hover {{ border-color: {p['muted']}; }}
QPushButton:pressed {{ background: {p['bg']}; }}
QPushButton:disabled {{ border-color: #30343B; }}
QPushButton:disabled QLabel {{ color: {p['disabled']}; }}
QPushButton[primary="true"] {{ background: {p['ok']}; border-color: {p['ok']}; }}
QPushButton[primary="true"]:hover {{ background: #4BBE68; border-color: #4BBE68; }}
QPushButton[primary="true"] QLabel {{ color: #0E1A11; font-weight: bold; }}
QPushButton[primary="true"]:disabled {{ background: #2A3B2F; border-color: #2A3B2F; }}
QPushButton[primary="true"]:disabled QLabel {{ color: {p['disabled']}; }}
QPushButton[big="true"] {{ min-height: 60px; }}
QPushButton[active="true"] {{ border-color: {p['ng']}; }}
QPushButton[active="true"] QLabel[role="name"] {{ color: {p['ng']}; }}

QFrame#navBar {{ background: {p['bg']}; border: none; border-bottom: 1px solid {p['border']}; }}
QFrame#navBar QLabel {{ background: transparent; }}
QPushButton#tab {{ border: none; border-bottom: 2px solid transparent; border-radius: 0; min-height: 34px; padding: 0 14px; color: {p['muted']}; background: transparent; }}
QPushButton#tab:hover {{ color: {p['text']}; }}
QPushButton#tab:checked {{ color: {p['text']}; border-bottom: 2px solid {p['accent']}; }}

QComboBox, QDateEdit {{ background: {p['video']}; border: 1px solid {p['border']}; border-radius: 2px; padding: 5px 8px; min-height: 22px; }}
QComboBox:focus, QDateEdit:focus {{ border-color: {p['accent']}; }}
QComboBox:disabled, QDateEdit:disabled {{ color: {p['disabled']}; background: {p['panel']}; }}
QComboBox QAbstractItemView {{ background: {p['video']}; border: 1px solid {p['border']}; selection-background-color: {p['accent_dim']}; outline: none; }}
QCalendarWidget QWidget {{ background: {p['panel']}; }}

QTableWidget {{ background: {p['video']}; border: 1px solid {p['border']}; border-radius: 2px; outline: none; gridline-color: {p['border']}; }}
QTableWidget::item {{ padding: 0 8px; border: none; }}
QTableWidget::item:selected {{ background: {p['accent_dim']}; }}
QHeaderView::section {{ background: {p['panel']}; color: {p['muted']}; border: none; border-bottom: 1px solid {p['border']}; padding: 6px 8px; font-size: 9pt; }}
QTableCornerButton::section {{ background: {p['panel']}; border: none; }}

QPlainTextEdit {{ background: {p['video']}; border: 1px solid {p['border']}; border-radius: 2px; font-family: "{MONO_FAMILY}"; font-size: 9pt; }}

QListWidget {{ background: {p['video']}; border: 1px solid {p['border']}; border-radius: 2px; outline: none; }}
QListWidget::item {{ padding: 7px 8px; border: none; }}
QListWidget::item:selected {{ background: {p['accent_dim']}; color: {p['text']}; border-left: 3px solid {p['accent']}; }}
QListWidget:disabled {{ color: {p['disabled']}; }}
QListWidget[ngMode="true"] {{ border-color: {p['ng']}; }}
QListWidget#defects {{ background: {p['bg']}; border: none; border-top: 1px solid {p['ng']}; padding: 4px 10px; }}
QListWidget#defects::item {{ background: {p['panel']}; border: 1px solid {p['border']}; border-radius: 3px; padding: 12px 22px; }}
QListWidget#defects::item:selected {{ background: {p['ng_dim']}; border: 1px solid {p['ng']}; color: {p['text']}; }}
"""
