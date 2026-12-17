"""면마다 어떤 카메라를 쓸지 고르는 창. 목록에서 고르거나, RTSP 주소와 영상 파일은 직접 입력한다."""
from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QVBoxLayout,
)

from vision_inspection.camera import _hide_password
from vision_inspection.multi_camera import FACES
from vision_inspection.widgets import FACE_NAMES

NONE_TEXT = "(사용 안 함)"


class CameraDialog(QDialog):
    """면별 카메라 선택. sources() 가 고른 결과를 설정 형식으로 돌려준다."""

    def __init__(self, current: dict[str, int | str], found: list[tuple[str, int | str]],
                 parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("카메라 설정")
        self.setMinimumWidth(560)
        # 화면에 보이는 글자 -> 설정 값. (RTSP 주소의 비밀번호는 화면에서 가린다)
        self._value: dict[str, int | str] = {}
        options = list(found)
        known = {v for _, v in found}
        # "usb3v:0" 처럼 순서 번호로 적힌 산업용 카메라는 찾은 카메라 목록의 같은 순서와 같은 것으로 본다
        industrial = [v for _, v in found if isinstance(v, str) and v.startswith("usb3v:")]
        current = dict(current)
        for face, v in current.items():
            if isinstance(v, str) and v.startswith("usb3v:") and v[6:].isdigit() \
                    and int(v[6:]) < len(industrial):
                current[face] = industrial[int(v[6:])]
        for v in current.values():
            if v not in known and v not in ("", None):
                text = _hide_password(v)
                if text not in self._value and all(text != t for t, _ in options):
                    options.append((text, v))
        for text, v in options:
            self._value[text] = v
        self.combos: dict[str, QComboBox] = {}
        form = QFormLayout()
        for face in FACES:
            box = QComboBox()
            box.setEditable(True)  # RTSP 주소나 영상 파일 경로는 직접 입력
            box.addItem(NONE_TEXT)
            box.addItems([t for t, _ in options])
            cur = current.get(face)
            match = next((t for t, v in options if v == cur and cur is not None), None)
            box.setCurrentText(match or NONE_TEXT)
            self.combos[face] = box
            form.addRow(f"{FACE_NAMES[face]} 면", box)
        note = QLabel(
            f"이 PC에서 찾은 카메라 {len(found)}대. 목록에서 고르거나 IP 주소만 입력하면 "
            "됩니다. (예: 192.168.1.41)\n다른 형식의 RTSP 주소나 영상 파일 경로도 직접 "
            "입력할 수 있습니다. usb3v 는 산업용 USB3 카메라이고, 시리얼 번호로 저장되어 "
            "연결 순서가 바뀌어도 같은 면에 쓰입니다.")
        note.setWordWrap(True)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText("저장")
        buttons.button(QDialogButtonBox.Cancel).setText("취소")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(note)
        lay.addLayout(form)
        lay.addWidget(buttons)

    def sources(self) -> dict[str, int | str]:
        """고른 결과. '사용 안 함'인 면은 뺀다. 직접 입력한 숫자는 웹캠 번호로 본다."""
        out: dict[str, int | str] = {}
        for face, box in self.combos.items():
            text = box.currentText().strip()
            if not text or text == NONE_TEXT:
                continue
            value = self._value.get(text, text)
            out[face] = int(value) if isinstance(value, str) and value.isdigit() else value
        return out
