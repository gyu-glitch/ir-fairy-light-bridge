# -*- coding: utf-8 -*-
"""리모컨 신호 중계 앱 (PC 쪽)

ESP32(ir-bridge 펌웨어)와 USB 로 연결해서
  1) 리모컨 버튼 신호를 배우고 (수신 모듈에 리모컨을 대고 누름)
  2) 배운 신호를 버튼으로 다시 보낸다.
배운 신호는 이 파일 옆의 ir_codes.json 에 저장된다.

실행: python ir_bridge_app.py
"""
import json
import os
import sys
import time

import serial
import serial.tools.list_ports
from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt
try:
    from PySide6 import QtMultimedia      # 영상 맞춤 하이라이트 (pip install PySide6_Addons)
except ImportError:
    QtMultimedia = None

import timeline as TL
import showline as SL

HERE = os.path.dirname(os.path.abspath(__import__('sys').executable if getattr(__import__('sys'), 'frozen', False) else __file__))  # exe 로 묶으면 exe 옆
NEC_TYPE = 3    # IRremoteESP8266 의 NEC 종류번호
CODES_PATH = os.path.join(HERE, 'ir_codes.json')

# (이름, 리모컨 버튼, 줄조명에서 일어나는 일)
ACTIONS = [
    # 대용량 점멸기 리모컨(타원형, 11/24 도착) 기준. 줄조명은 빨강 채널 = L1, 초록 채널 = L2 로 물린다.
    ('on', '켜기 (초록 전원)', '전체 켜기'),
    ('off', '끄기 (빨강 전원)', '전체 끄기'),
    ('both', 'W', '두 묶음 다 켜짐'),
    ('l1', 'R', '한쪽 묶음만 (11/24 실물 확인)'),
    ('l2', 'G', '다른 쪽 묶음만 (11/24 실물 확인)'),
    ('blue', 'B', '두 묶음 다 꺼짐 (11/24 실물 확인)'),
    ('yellow', '노랑 버튼', '두 묶음 다 켜짐'),
    ('orange', '주황 버튼', 'L1 밝게, L2 약하게'),
    # 아래 여섯 개는 색 버튼 줄. 두 묶음의 켜짐 정도가 버튼마다 정해져 있어 누르면 상태가 딱 정해진다.
    # A = R 버튼에 켜지는 묶음, B = G 버튼에 켜지는 묶음. 정도는 색 이름에서 짐작한 것으로 실물 확인 전.
    ('a1', '파랑 줄 2째 (남색)', 'A 만 가장 낮게'),
    ('a2', '파랑 줄 3째 (보라)', 'A 만 낮게'),
    ('a3', '파랑 줄 4째 (자주)', 'A 만 중간'),
    ('a4', '파랑 줄 5째 (분홍)', 'A 만 높게'),
    ('b1', '빨강 줄 2째 (다홍)', 'A 끝까지, B 가장 낮게'),
    ('b2', '빨강 줄 3째 (진주황)', 'A 끝까지, B 낮게'),
    ('bright_up', '밝기 올림', '한 단계 밝게 (누를 때마다 살짝 깜빡임, FADE 중엔 안 먹음)'),
    ('bright_down', '밝기 내림', '한 단계 어둡게 (누를 때마다 살짝 깜빡임, 10번이면 꺼짐)'),
    ('flash', 'FLASH', '내장 연출'),
    ('strobe', 'STROBE', '내장 연출'),
    ('fade', 'FADE', 'A만 → B 서서히 켜짐 → A 서서히 꺼짐 → 어둠 → A 서서히 켜짐, 한 바퀴 약 30초, 누르면 처음부터'),
    ('smooth', 'SMOOTH', 'FADE 와 같은 움직임 (11/25 카메라 확인)'),
]


# 24버튼 RGB 리모컨의 표준 값. 11/24 에 이 리모컨에서 읽힌 12개가 이 표와 전부 같았다.
# 배운 값(ir_codes.json)이 있으면 그쪽이 먼저고, 없는 버튼만 이 표로 보낸다.
STANDARD_CODES = {
    'on': 0xF7C03F, 'off': 0xF740BF, 'both': 0xF7E01F, 'l1': 0xF720DF, 'l2': 0xF7A05F, 'blue': 0xF7609F,
    'yellow': 0xF728D7, 'orange': 0xF708F7, 'bright_up': 0xF700FF, 'bright_down': 0xF7807F,
    'flash': 0xF7D02F, 'strobe': 0xF7F00F, 'fade': 0xF7C837, 'smooth': 0xF7E817,
    'a1': 0xF750AF, 'a2': 0xF7708F, 'a3': 0xF748B7, 'a4': 0xF76897, 'b1': 0xF710EF, 'b2': 0xF730CF,
}


def standard_code(key):
    value = STANDARD_CODES.get(key)
    if value is None:
        return None
    return {'type': NEC_TYPE, 'name': 'NEC', 'value': '%X' % value, 'bits': 32, 'khz': 38, 'raw': [], 'source': 'table'}


def parse_ir_line(text):
    """보드가 보낸 'IR <종류번호> <종류이름> <16진값> <비트수> RAW <kHz> <us,us,...>' 한 줄을 풀어낸다."""
    parts = text.strip().split(' ')
    if len(parts) < 8 or parts[0] != 'IR' or parts[5] != 'RAW':
        return None
    try:
        raw = [int(x) for x in parts[7].split(',') if x]
        return {'type': int(parts[1]), 'name': parts[2], 'value': parts[3].upper(), 'bits': int(parts[4]),
                'khz': int(parts[6]), 'raw': raw}
    except ValueError:
        return None




def nec_from_raw(raw):
    """읽은 그대로의 길이들에서 NEC 방식 32비트 값을 뽑는다. NEC 가 아니거나 깨졌으면 None.

    다리 두 개짜리 수광 부품은 켜진 구간을 길게, 꺼진 구간을 짧게 읽어서 보드가 종류를 못 알아본다.
    켜짐+꺼짐을 합친 한 칸 길이(0 = 약 1125, 1 = 약 2250 마이크로초)는 그대로라서 그것으로 판정한다.
    마지막 바이트가 셋째 바이트의 뒤집힌 값인지까지 맞아야 인정한다.
    """
    # 수광 부품이 순간적으로 튀어서 생긴 아주 짧은 마디(60 마이크로초 미만)는 바로 다음 마디에 합친다
    clean, carry = [], 0
    for x in raw:
        x += carry
        carry = 0
        if x < 60:
            carry = x
        else:
            clean.append(x)
    raw = clean
    if len(raw) < 66 or not (7000 <= raw[0] <= 11000) or not (3000 <= raw[1] <= 5500):
        return None
    value = 0
    for i in range(32):
        period = raw[2 + 2 * i] + raw[3 + 2 * i]
        if 800 <= period <= 1500:
            bit = 0
        elif 1900 <= period <= 2700:
            bit = 1
        else:
            return None
        value = (value << 1) | bit
    if ((value >> 8) & 0xFF) ^ (value & 0xFF) != 0xFF:
        return None
    return value


def tidy_code(code):
    """보드가 종류를 못 알아본 신호라도 NEC 로 풀리면 NEC 값으로 바꿔서 돌려준다."""
    if code.get('type', -1) <= 0:
        value = nec_from_raw(code.get('raw', []))
        if value is not None:
            return {'type': NEC_TYPE, 'name': 'NEC', 'value': '%X' % value, 'bits': 32,
                    'khz': code.get('khz', 38), 'raw': code.get('raw', [])}
    return code


def command_for(code):
    """배운 신호 하나를 보드로 보낼 명령 한 줄로 바꾼다. 종류를 아는 신호는 값으로, 모르는 신호는 읽은 그대로."""
    if code.get('type', -1) > 0 and code.get('bits', 0) > 0:
        return 'SEND %d %s %d 0' % (code['type'], code['value'], code['bits'])
    return 'RAW %d %s' % (code.get('khz', 38), ','.join(str(x) for x in code['raw']))


def load_codes(path=CODES_PATH):
    if os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    return {}


def save_codes(codes, path=CODES_PATH):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(codes, f, ensure_ascii=False, indent=1)


class Bridge(QtCore.QObject):
    """시리얼 포트 하나. 받은 줄은 line 신호로 내보낸다."""
    line = QtCore.Signal(str)
    state = QtCore.Signal(bool, str)
    checked = QtCore.Signal(bool)        # 연 포트에서 중계 보드가 답했는지 (True = OK IRBRIDGE 받음)
    acked = QtCore.Signal(bool, str)     # 보낸 신호 하나: 보드가 '보냈다'고 답함(True) / 답 없음·오류(False)
    ID_WAIT = 4.0                        # 포트를 열고 이만큼 안에 보드가 답해야 함

    def __init__(self, parent=None):
        super().__init__(parent)
        self.ser = None
        self.port = ''
        self.alive = False               # 보드가 ID 에 답함
        self.sent_ok = 0                 # 보드가 '보냈다'고 답한 신호 수
        self.pending = []                # 답을 기다리는 신호 [(보낸 시각, 명령)]
        self.opened_at = 0.0
        self.buf = b''
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(20)
        self.timer.timeout.connect(self._poll)

    def open(self, port):
        self.close()
        try:
            s = serial.Serial()
            s.port, s.baudrate, s.timeout, s.write_timeout = port, 115200, 0, 1
            # DTR·RTS 를 내린 채로 연다: ESP32 보드의 자동 리셋 회로가 보드를 리셋·다운로드 상태로 붙잡지 않게
            s.dtr = False
            s.rts = False
            s.open()
            self.ser = s
        except (serial.SerialException, OSError, ValueError) as e:
            self.ser = None
            self.state.emit(False, '포트를 열지 못했습니다: %s' % e)
            return False
        self.port, self.alive, self.sent_ok, self.pending = port, False, 0, []
        self.opened_at = time.monotonic()
        self.buf = b''
        self.timer.start()
        self.state.emit(True, port)
        ser = self.ser
        for ms in (300, 1500, 3000):     # 보드가 켜지는 중이면 놓칠 수 있어 몇 번 물어봄
            QtCore.QTimer.singleShot(ms, lambda: self.ser is ser and not self.alive and self.send('ID'))
        QtCore.QTimer.singleShot(int(self.ID_WAIT * 1000), lambda: self.ser is ser and not self.alive and self.checked.emit(False))
        return True

    def close(self):
        self.timer.stop()
        if self.ser is not None:
            try:
                self.ser.close()
            except (serial.SerialException, OSError):
                pass
        self.ser = None
        self.alive = False
        self.pending = []
        self.state.emit(False, '')

    def send(self, text):
        if self.ser is None:
            return False
        try:
            self.ser.write((text + '\n').encode('ascii'))
        except (serial.SerialException, OSError) as e:
            self.state.emit(False, '보내기 실패: %s' % e)
            self.close()
            return False
        if text.startswith(('SEND', 'RAW')):
            self.pending.append((time.monotonic(), text))
        return True

    def _poll(self):
        if self.ser is None:
            return
        now = time.monotonic()
        while self.pending and now - self.pending[0][0] > 1.5:     # 1.5초 넘게 답이 없으면 안 나간 것
            _, cmd = self.pending.pop(0)
            self.acked.emit(False, '보드가 답하지 않음 (%s)' % cmd[:24])
        try:
            data = self.ser.read(4096)
        except (serial.SerialException, OSError) as e:
            self.state.emit(False, '연결이 끊겼습니다: %s' % e)
            self.close()
            return
        if not data:
            return
        self.buf += data
        while b'\n' in self.buf:
            one, self.buf = self.buf.split(b'\n', 1)
            text = one.decode('ascii', 'replace').strip()
            if not text:
                continue
            if text.startswith('OK IRBRIDGE') and not self.alive:
                self.alive = True
                self.checked.emit(True)
            elif text in ('OK SEND', 'OK RAW') and self.pending:
                self.pending.pop(0)
                self.sent_ok += 1
                self.acked.emit(True, text)
            elif text.startswith('ERR') and self.pending:
                self.pending.pop(0)
                self.acked.emit(False, '보드 오류: %s' % text)
            self.line.emit(text)


class TimelineBar(QtWidgets.QWidget):
    """타임라인 한 줄 그림: 줄마다 눈금 하나, 재생 위치는 세로선."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(46)
        self.length, self.times, self.pos = 1.0, [], None

    def set_data(self, length, times):
        self.length, self.times = max(0.1, length), list(times)
        self.update()

    def set_pos(self, pos):
        self.pos = pos
        self.update()

    def paintEvent(self, _):
        p = QtGui.QPainter(self)
        w, h = self.width() - 2, self.height() - 2
        p.fillRect(1, 1, w, h, QtGui.QColor(40, 42, 48))
        p.setPen(QtGui.QColor(120, 124, 132))
        step = 10 if self.length <= 120 else 30
        t = 0
        while t <= self.length:
            x = 1 + int(w * t / self.length)
            p.drawLine(x, h - 8, x, h)
            p.drawText(x + 2, h - 10, '%d' % t)
            t += step
        p.setPen(QtGui.QPen(QtGui.QColor(255, 196, 80), 2))
        for t in self.times:
            x = 1 + int(w * min(t, self.length) / self.length)
            p.drawLine(x, 4, x, h - 22)
        if self.pos is not None:
            p.setPen(QtGui.QPen(QtGui.QColor(240, 176, 64), 2))
            x = 1 + int(w * min(self.pos, self.length) / self.length)
            p.drawLine(x, 1, x, h)
        p.end()


class VideoView(QtWidgets.QWidget):
    """앱 화면 안에 심은 하이라이트 영상 칸. 조명 시각은 이 영상의 재생 위치를 따라감."""

    def __init__(self, parent=None):
        super().__init__(parent)
        # 영상 프레임을 받아 그림으로 그림 (따로 뜨는 창·네이티브 표면 없이 앱 화면 안에)
        self.view = QtWidgets.QLabel(self)
        self.view.setAlignment(QtCore.Qt.AlignCenter)
        self.view.setStyleSheet('background:black;')
        self.view.setMinimumSize(1, 1)
        self.view.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Ignored)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.view)
        self.setMinimumHeight(220)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)
        self.audio = QtMultimedia.QAudioOutput(self)
        self.player = QtMultimedia.QMediaPlayer(self)
        self.player.setAudioOutput(self.audio)
        self.sink = QtMultimedia.QVideoSink(self)
        self.player.setVideoSink(self.sink)
        self.sink.videoFrameChanged.connect(self.on_frame)
        self.last = None
        self.started = False
        self.src = None

    def on_frame(self, frame):
        img = frame.toImage()
        if img.isNull():
            return
        self.last = img
        self.show_last()

    def show_last(self):
        if self.last is not None:
            self.view.setPixmap(QtGui.QPixmap.fromImage(self.last).scaled(
                self.view.size(), QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation))

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self.show_last()

    def load(self, path):
        """멈춰 있을 때 첫 장면을 보여 둠."""
        if path and os.path.exists(path) and path != self.src:
            self.src = path
            self.player.setSource(QtCore.QUrl.fromLocalFile(path))
            self.player.pause()

    def start(self, path):
        if path != self.src:
            self.src = path
            self.player.setSource(QtCore.QUrl.fromLocalFile(path))
        self.player.setPosition(0)
        self.player.play()
        self.started = True

    def playing(self):
        return self.started and self.player.playbackState() == QtMultimedia.QMediaPlayer.PlayingState

    def pos(self):
        return self.player.position() / 1000.0

    def stop(self):
        if self.started:
            self.player.pause()
            self.player.setPosition(0)
        self.started = False

    def preview(self, path, sec):
        """멈춘 채 그 장면을 보여 줌 (타임라인을 눌렀을 때)."""
        if not path or not os.path.exists(path):
            return
        if path != self.src:
            self.src = path
            self.player.setSource(QtCore.QUrl.fromLocalFile(path))
        self.player.setPosition(int(max(0.0, sec) * 1000))
        self.player.pause()


class TimelinePanel(QtWidgets.QWidget):
    """타임라인 탭: 내보내기 버튼, 줄 그림, 순서표 편집."""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.keys = [k for k, _, _ in ACTIONS]
        self.timelines = TL.load_timelines(self.keys)
        self.player = TL.TimelinePlayer(lambda key: win.send_action(key, quiet=True), time.monotonic)
        self.player.timelines = self.timelines
        self.loading = False

        self.amb_btn = QtWidgets.QPushButton('앰비언트 내보내기')
        self.hl_btn = QtWidgets.QPushButton('하이라이트 내보내기')
        self.stop_btn = QtWidgets.QPushButton('멈춤')
        for b in (self.amb_btn, self.hl_btn, self.stop_btn):
            b.setMinimumHeight(44)
        self.back_box = QtWidgets.QCheckBox('하이라이트가 끝나면 앰비언트로 돌아감')
        self.back_box.setChecked(True)
        self.video = VideoView(self) if QtMultimedia else None
        self.video_box = QtWidgets.QCheckBox('하이라이트 영상 같이 틀기')
        self.video_box.setChecked(self.video is not None)
        self.video_box.setEnabled(self.video is not None)
        self.video_key = None               # 영상이 딸린 타임라인 중 지금 영상을 튼 것
        self.now_lab = QtWidgets.QLabel('멈춰 있음')
        self.amb_btn.clicked.connect(lambda: self.start('ambient'))
        self.hl_btn.clicked.connect(lambda: self.start('highlight'))
        self.stop_btn.clicked.connect(self.stop)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.amb_btn, 1)
        row.addWidget(self.hl_btn, 1)
        row.addWidget(self.stop_btn)

        # 프리셋: 골라서 바로 내보내거나, 앰비언트·하이라이트 자리에 넣음
        self.preset_box = QtWidgets.QComboBox()
        for i, pr in enumerate(TL.PRESETS):
            self.preset_box.addItem('[%s] %s' % (pr['wiring'], pr['name']), i)
        self.preset_desc = QtWidgets.QLabel()
        self.preset_desc.setWordWrap(True)
        self.preview_btn = QtWidgets.QPushButton('이 프리셋 바로 내보내기')
        self.to_amb_btn = QtWidgets.QPushButton('앰비언트 자리에 넣기')
        self.to_hl_btn = QtWidgets.QPushButton('하이라이트 자리에 넣기')
        self.preset_box.currentIndexChanged.connect(self.on_preset)
        self.preview_btn.clicked.connect(self.preview_preset)
        self.to_amb_btn.clicked.connect(lambda: self.use_preset('ambient'))
        self.to_hl_btn.clicked.connect(lambda: self.use_preset('highlight'))
        prow = QtWidgets.QHBoxLayout()
        prow.addWidget(QtWidgets.QLabel('프리셋'))
        prow.addWidget(self.preset_box, 1)
        for wdg in (self.preview_btn, self.to_amb_btn, self.to_hl_btn):
            prow.addWidget(wdg)

        self.bars = {}
        bars = QtWidgets.QGridLayout()
        for r, k in enumerate(TL.TL_KEYS):
            bar = TimelineBar()
            bars.addWidget(QtWidgets.QLabel(TL.TL_NAMES[k]), r, 0)
            bars.addWidget(bar, r, 1)
            self.bars[k] = bar
        bars.setColumnStretch(1, 1)

        self.pick = QtWidgets.QComboBox()
        for k in TL.TL_KEYS:
            self.pick.addItem(TL.TL_NAMES[k], k)
        self.pick.setCurrentIndex(1)
        self.shown = self.pick.currentData()      # 지금 표에 떠 있는 타임라인
        self.len_spin = QtWidgets.QDoubleSpinBox()
        self.len_spin.setRange(1, 3600)
        self.len_spin.setDecimals(1)
        self.len_spin.setSuffix(' 초')
        self.loop_box = QtWidgets.QCheckBox('반복')
        self.add_btn = QtWidgets.QPushButton('줄 추가')
        self.del_btn = QtWidgets.QPushButton('줄 삭제')
        self.save_btn = QtWidgets.QPushButton('저장')
        self.reset_btn = QtWidgets.QPushButton('처음 초안으로')
        edit = QtWidgets.QHBoxLayout()
        for wdg in (QtWidgets.QLabel('고칠 타임라인'), self.pick, QtWidgets.QLabel('길이'), self.len_spin, self.loop_box):
            edit.addWidget(wdg)
        edit.addStretch(1)
        for wdg in (self.add_btn, self.del_btn, self.reset_btn, self.save_btn):
            edit.addWidget(wdg)

        # 패턴 넣기: 좌우 교대 같은 되풀이를 간격(속도)을 정해 표에 한꺼번에 채움. 간격을 처음/끝 다르게 주면 점점 빨라지거나 느려짐
        self.pat_box = QtWidgets.QComboBox()
        for name in TL.PATTERNS:
            self.pat_box.addItem(name)

        def num(lo, hi, val, suffix, step=0.05):
            w = QtWidgets.QDoubleSpinBox()
            w.setRange(lo, hi)
            w.setDecimals(2)
            w.setSingleStep(step)
            w.setValue(val)
            w.setSuffix(suffix)
            return w
        self.pat_start = num(0, 3600, 0.0, ' 초부터', 0.5)
        self.pat_len = num(0.5, 600, 8.0, ' 초 동안', 0.5)
        self.pat_gap0 = num(TL.FAST_GAP, 10, 1.0, ' 초 간격에서')
        self.pat_gap1 = num(TL.FAST_GAP, 10, 0.3, ' 초 간격으로')
        self.pat_btn = QtWidgets.QPushButton('패턴을 표에 넣기')
        self.pat_btn.clicked.connect(self.insert_pattern)
        pat = QtWidgets.QHBoxLayout()
        for wdg in (QtWidgets.QLabel('패턴'), self.pat_box, self.pat_start, self.pat_len, self.pat_gap0, self.pat_gap1, self.pat_btn):
            pat.addWidget(wdg)
        pat.addStretch(1)

        self.table = QtWidgets.QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(['시각 (초)', '누를 버튼', '횟수', '걸리는 시간', '메모'])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(0, 100)
        self.table.setColumnWidth(1, 300)
        self.table.setColumnWidth(2, 70)
        self.table.setColumnWidth(3, 100)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)

        # 화면 배치는 Window 가 함 (이 패널은 부품과 재생·편집 처리만 맡음)
        self.track = SL.EffectTrack()
        self.track.edited.connect(self.on_show_edit)
        self.track.seek.connect(self.on_seek)
        self.track.willEdit.connect(self.remember)
        self.history, self.future = [], []
        if self.video:
            self.video.load(TL.video_path(self.timelines['highlight']))
        self.save_btn.setText('표 내용 적용')

        self.pick.currentIndexChanged.connect(self.on_pick)
        self.add_btn.clicked.connect(self.add_row)
        self.del_btn.clicked.connect(self.del_row)
        self.save_btn.clicked.connect(self.save)
        self.reset_btn.clicked.connect(self.reset)
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(20)
        self.timer.timeout.connect(self.on_tick)
        self.load_table()
        self.refresh_bars()
        self.on_preset()
        self.refresh_buttons()

    # ---- 프리셋
    def on_preset(self):
        pr = TL.PRESETS[self.preset_box.currentData()]
        self.preset_desc.setText('%s (%s, %s용)\n%s' %(pr['desc'], pr['wiring'], TL.TL_NAMES[pr['role']], pr.get('look', '')))

    def preview_preset(self):
        pr = TL.PRESETS[self.preset_box.currentData()]
        self.timelines['preview'] = TL.clean_timeline(pr['tl'], self.keys)
        self.player.timelines = self.timelines
        self.player.play_smooth('preview', None)
        self.timer.start()
        self.win.note('프리셋 내보내기: %s%s' % (pr['name'], self.wait_note()))

    def use_preset(self, key):
        pr = TL.PRESETS[self.preset_box.currentData()]
        self.apply_table()
        self.timelines[key] = TL.clean_timeline(pr['tl'], self.keys)
        self.pick.setCurrentIndex(TL.TL_KEYS.index(key))
        self.load_table()
        self.refresh_bars()
        self.win.note('%s 자리에 "%s" 넣음 (저장을 눌러야 다음에도 남음)' % (TL.TL_NAMES[key], pr['name']))

    # ---- 재생
    def start(self, key):
        self.apply_table()
        self.player.timelines = self.timelines
        after = 'ambient' if (key == 'highlight' and self.back_box.isChecked()) else None
        self.stop_video()
        self.player.play_smooth(key, after)
        self.timer.start()
        self.win.note('%s 내보내기 시작%s' % (TL.TL_NAMES[key], self.wait_note()))

    def wait_note(self):
        if self.player.pending:
            return ' (B 가 다 꺼진 뒤 넘어가려고 %.0f초 기다림 - 툭 끊기지 않게)' % self.player.wait_left()
        return ''

    def stop(self):
        was = self.player.current
        self.stop_video()
        self.player.stop()
        self.timer.stop()
        for bar in self.bars.values():
            bar.set_pos(None)
        self.now_lab.setText('멈춰 있음')
        if was:
            self.win.note('타임라인 멈춤 (조명은 마지막 상태 그대로)')

    def stop_video(self):
        if self.video:
            self.video.stop()
        self.video_key = None

    def follow_video(self):
        """영상이 딸린 타임라인이면 때맞춰 영상을 틀고, 조명 시각을 영상 재생 위치에 맞춤 (영상이 늦게 뜬 만큼 조명도 늦춤)."""
        cur = self.player.current
        tl = self.timelines.get(cur) if cur else None
        path = TL.video_path(tl) if tl else None
        if self.video_key and self.video_key != cur:
            self.stop_video()
        if not (path and self.video and self.video_box.isChecked()):
            return
        at = tl.get('video_at', 0.0)
        pos = self.player.position()
        if self.video_key is None and pos >= at:
            if not os.path.exists(path):
                self.win.note('영상 파일이 없음: %s' % path)
                self.video_key = cur
                return
            self.video.start(path)
            self.video_key = cur
            self.win.note('영상 시작: %s' % os.path.basename(path))
        elif self.video_key == cur and self.video.playing():
            want = at + self.video.pos()
            if abs(pos - want) > 0.1:
                self.player.t0 = self.player.clock() - want
        elif self.video_key == cur and self.video.started and self.video.pos() > 1.0 and not self.video.playing():
            self.video.stop()               # 영상 끝남

    def on_tick(self):
        before = self.player.current
        self.follow_video()
        sent = self.player.tick()
        if sent and sent[1][3]:
            name, step = sent
            times = ' x%d' % step[4] if step[4] > 1 else ''
            self.win.note('%s %5.1f초  %s%s  %s' % (TL.TL_NAMES[name], step[0], self.win.button_name(step[1]), times, step[2]))
        cur = self.player.current
        if cur != before and cur:
            self.win.note('%s 로 넘어감' % TL.TL_NAMES[cur])
        if not cur:
            self.stop()
            return
        pos = self.player.position()
        for k, bar in self.bars.items():
            bar.set_pos(pos if k == cur else None)
        if cur == self.shown:
            self.win.show_pos(pos)
        wait = ''
        if self.player.pending:
            wait = '   -> %s 대기 %.0f초' % (TL.TL_NAMES[self.player.pending[0]], self.player.wait_left())
        self.now_lab.setText('%s  %.1f / %.1f초%s' % (TL.TL_NAMES[cur], pos, self.timelines[cur]['length'], wait))

    def refresh_buttons(self):
        ok = self.win.bridge.ser is not None
        self.amb_btn.setEnabled(ok)
        self.hl_btn.setEnabled(ok)
        self.preview_btn.setEnabled(ok)
        if not ok and self.player.current:
            self.stop()

    # ---- 순서표
    def on_pick(self):
        self.apply_table()                  # 보던 타임라인에 고친 것을 먼저 담아 둠
        self.shown = self.pick.currentData()
        self.load_table()

    def on_show_edit(self):
        """효과 막대에서 고친 것을 표·재생기에 반영하고 바로 저장 (고른 막대는 그대로)."""
        row = self.track.sel_row()
        keep = (row[0], row[1]) if row else None
        self.timelines[self.shown] = TL.clean_timeline(self.timelines[self.shown], self.keys)
        self.player.timelines = self.timelines
        self.load_table(keep)
        TL.save_timelines(self.timelines)

    def remember(self):
        """되돌리기용으로 고치기 전 모습을 남김."""
        self.history.append((self.shown, json.loads(json.dumps(self.timelines[self.shown]))))
        del self.history[:-100]
        self.future.clear()

    def undo(self, redo=False):
        src, dst = (self.future, self.history) if redo else (self.history, self.future)
        if not src:
            return
        key, tl = src.pop()
        dst.append((key, json.loads(json.dumps(self.timelines[key]))))
        self.timelines[key] = tl
        self.player.timelines = self.timelines
        if key != self.shown:
            self.pick.setCurrentIndex(TL.TL_KEYS.index(key))
        self.load_table()
        TL.save_timelines(self.timelines)
        self.win.note('다시 하기' if redo else '되돌리기')

    def on_seek(self, t):
        tl = self.timelines[self.shown]
        if self.video and not self.player.current and tl.get('video'):
            self.video.preview(TL.video_path(tl), t - tl.get('video_at', 0.0))
        self.win.show_pos(t, seek=True)

    def load_table(self, keep=None):
        tl = self.timelines[self.shown]
        if hasattr(self, 'track'):
            self.track.set_timeline(tl, keep)
        self.table.setRowCount(0)
        for t, key, note, count, span in tl['steps']:
            self._insert_row(self.table.rowCount(), t, key, note, count, span)
        self.len_spin.setValue(tl['length'])
        self.loop_box.setChecked(tl['loop'])

    def _insert_row(self, r, t, key, note, count=1, span=0.0):
        self.table.insertRow(r)
        spin = QtWidgets.QDoubleSpinBox()
        spin.setRange(0, 3600)
        spin.setDecimals(1)
        spin.setSingleStep(0.1)
        spin.setValue(t)
        box = QtWidgets.QComboBox()
        for k, button, what in ACTIONS:
            box.addItem('%s  ·  %s' % (button, what), k)
        box.setCurrentIndex(self.keys.index(key) if key in self.keys else 0)
        cnt = QtWidgets.QSpinBox()
        cnt.setRange(1, 60)
        cnt.setValue(count)
        cnt.setSuffix(' 번')
        dur = QtWidgets.QDoubleSpinBox()
        dur.setRange(0, 600)
        dur.setDecimals(1)
        dur.setSingleStep(0.5)
        dur.setSuffix(' 초')
        dur.setValue(span)
        self.table.setCellWidget(r, 0, spin)
        self.table.setCellWidget(r, 1, box)
        self.table.setCellWidget(r, 2, cnt)
        self.table.setCellWidget(r, 3, dur)
        self.table.setItem(r, 4, QtWidgets.QTableWidgetItem(note))

    def insert_pattern(self):
        tl = self.apply_table()
        rows = TL.pattern_rows(self.pat_box.currentText(), self.pat_start.value(), self.pat_len.value(),
                               self.pat_gap0.value(), self.pat_gap1.value())
        self.timelines[self.shown] = TL.clean_timeline(dict(TL.extras(tl), length=tl['length'], loop=tl['loop'], steps=tl['steps'] + rows), self.keys)
        self.load_table()
        self.refresh_bars()
        self.win.note('패턴 "%s" %d줄 넣음 (%.1f초부터 %.1f초 동안)' % (self.pat_box.currentText(), len(rows), self.pat_start.value(), self.pat_len.value()))

    def add_row(self):
        r = self.table.currentRow()
        t = self.table.cellWidget(r, 0).value() + 1.0 if r >= 0 else 0.0
        self._insert_row(r + 1 if r >= 0 else self.table.rowCount(), t, 'both', '')

    def del_row(self):
        r = self.table.currentRow()
        if r >= 0:
            self.table.removeRow(r)

    def apply_table(self):
        """표에 적힌 것을 표에 떠 있는 타임라인에 반영 (시각 순으로 다시 줄 세움)."""
        steps = []
        for r in range(self.table.rowCount()):
            item = self.table.item(r, 4)
            steps.append([self.table.cellWidget(r, 0).value(), self.table.cellWidget(r, 1).currentData(), item.text() if item else '',
                          self.table.cellWidget(r, 2).value(), self.table.cellWidget(r, 3).value()])
        tl = TL.clean_timeline(dict(TL.extras(self.timelines.get(self.shown, {})), length=self.len_spin.value(),
                                    loop=self.loop_box.isChecked(), steps=steps), self.keys)
        self.timelines[self.shown] = tl
        self.refresh_bars()
        return tl

    def save(self):
        self.remember()
        self.apply_table()
        TL.save_timelines(self.timelines)
        self.load_table()
        self.win.note('표 내용 적용·저장: %s' % TL.TIMELINES_PATH)

    def reset(self):
        self.remember()
        self.timelines[self.shown] = TL.clean_timeline(TL.default_timelines()[self.shown], self.keys)
        self.load_table()
        TL.save_timelines(self.timelines)

    def refresh_bars(self):
        if hasattr(self, 'track') and self.track.tl is not self.timelines[self.shown]:
            self.track.set_timeline(self.timelines[self.shown])
        for k, bar in self.bars.items():
            bar.set_data(self.timelines[k]['length'], [s[0] for s in TL.expand(self.timelines[k])])


class Window(QtWidgets.QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('리모컨 신호 중계')
        self.codes = load_codes()
        self.learning = None            # 지금 배우는 동작 이름
        self.bridge = Bridge(self)
        self.bridge.line.connect(self.on_line)
        self.bridge.state.connect(self.on_state)
        self.bridge.checked.connect(self.on_checked)
        self.bridge.acked.connect(lambda ok, t: None if ok else self.note(t))

        top = QtWidgets.QHBoxLayout()
        self.port_box = QtWidgets.QComboBox()
        self.port_box.setMinimumWidth(260)
        self.refresh_btn = QtWidgets.QPushButton('포트 다시 찾기')
        self.connect_btn = QtWidgets.QPushButton('연결')
        self.status = QtWidgets.QLabel('연결 안 됨')
        top.addWidget(QtWidgets.QLabel('보드 포트'))
        top.addWidget(self.port_box)
        top.addWidget(self.refresh_btn)
        top.addWidget(self.connect_btn)
        top.addWidget(self.status, 1)
        self.refresh_btn.clicked.connect(self.refresh_ports)
        self.connect_btn.clicked.connect(self.toggle_connect)

        grid = QtWidgets.QGridLayout()
        grid.setColumnStretch(2, 1)
        for col, title in enumerate(['리모컨 버튼', '줄조명에서', '배운 신호', '', '']):
            lab = QtWidgets.QLabel(title)
            lab.setStyleSheet('font-weight: bold;')
            grid.addWidget(lab, 0, col)
        self.rows = {}
        for r, (key, button, what) in enumerate(ACTIONS, start=1):
            code_lab = QtWidgets.QLabel()
            learn_btn = QtWidgets.QPushButton('배우기')
            send_btn = QtWidgets.QPushButton('보내기')
            send_btn.setMinimumWidth(110)
            learn_btn.clicked.connect(lambda _=False, k=key: self.start_learn(k))
            send_btn.clicked.connect(lambda _=False, k=key: self.send_action(k))
            grid.addWidget(QtWidgets.QLabel(button), r, 0)
            grid.addWidget(QtWidgets.QLabel(what), r, 1)
            grid.addWidget(code_lab, r, 2)
            grid.addWidget(learn_btn, r, 3)
            grid.addWidget(send_btn, r, 4)
            self.rows[key] = (code_lab, learn_btn, send_btn)

        self.log = QtWidgets.QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(500)

        buttons_page = QtWidgets.QWidget()
        buttons_page.setLayout(grid)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(buttons_page)
        self.tl_panel = P = TimelinePanel(self)
        P.hide()

        # ---- 화면 (트리 조명 앱과 같은 편집기 모양: 위 = 내보내기·보드, 가운데 = 영상, 오른쪽 = 고른 막대, 아래 = 타임라인)
        topw = QtWidgets.QWidget()
        topw.setObjectName('panel')
        tb = QtWidgets.QHBoxLayout(topw)
        tb.setContentsMargins(10, 6, 10, 6)
        tb.setSpacing(8)
        P.hl_btn.setText('▶  하이라이트 내보내기')
        P.hl_btn.setObjectName('go')
        P.hl_btn.setToolTip('줄조명으로 하이라이트를 내보냄 (영상도 함께). 끝나면 앰비언트로 (Ctrl+T)')
        P.amb_btn.setText('앰비언트로')
        P.amb_btn.setObjectName('big')
        P.stop_btn.setText('■  멈춤')
        P.stop_btn.setObjectName('big')
        for b in (P.hl_btn, P.amb_btn, P.stop_btn):
            b.setMinimumHeight(0)
            tb.addWidget(b)
        tb.addSpacing(12)
        P.now_lab.setObjectName('dim')
        tb.addWidget(P.now_lab, 1)
        tb.addWidget(QtWidgets.QLabel('보드'))
        tb.addWidget(self.port_box)
        tb.addWidget(self.refresh_btn)
        tb.addWidget(self.connect_btn)
        self.status.setObjectName('dim')
        tb.addWidget(self.status)
        self.refresh_btn.setText('다시 찾기')

        # 가운데: 미리보기(영상 + 줄조명 예상) / 리모컨 버튼 / 기록
        self.lamp = SL.LampPreview()
        prev = QtWidgets.QWidget()
        pl = QtWidgets.QVBoxLayout(prev)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(0)
        if P.video:
            pl.addWidget(P.video, 1)
        pl.addWidget(self.lamp)
        self.center = QtWidgets.QTabWidget()
        self.center.addTab(prev, '미리보기')
        self.center.addTab(scroll, '리모컨 버튼 (배우기·보내기)')
        self.center.addTab(self.log, '기록')

        # 오른쪽: 고른 막대 / 프리셋 / 숫자 표
        self.inspector = SL.Inspector(P.track)
        insp = QtWidgets.QWidget()
        il = QtWidgets.QVBoxLayout(insp)
        il.setContentsMargins(0, 0, 0, 8)
        il.addWidget(self.inspector, 1)
        for w in (P.back_box, P.video_box):
            w.setContentsMargins(12, 0, 0, 0)
            il.addWidget(w)
        P.back_box.setText('하이라이트가 끝나면 앰비언트로 돌아감')
        P.video_box.setText('하이라이트 때 영상도 틀기')
        pre = QtWidgets.QWidget()
        prl = QtWidgets.QVBoxLayout(pre)
        prl.setContentsMargins(12, 10, 12, 10)
        prl.addWidget(P.preset_box)
        prl.addWidget(P.preset_desc)
        for b in (P.to_hl_btn, P.to_amb_btn, P.preview_btn):
            prl.addWidget(b)
        prl.addStretch(1)
        tab = QtWidgets.QWidget()
        tl_ = QtWidgets.QVBoxLayout(tab)
        tl_.setContentsMargins(6, 6, 6, 6)
        trow = QtWidgets.QHBoxLayout()
        for b in (P.add_btn, P.del_btn, P.save_btn):
            trow.addWidget(b)
        tl_.addLayout(trow)
        tl_.addWidget(P.table, 1)
        pg = QtWidgets.QGridLayout()
        pg.addWidget(P.pat_box, 0, 0, 1, 2)
        pg.addWidget(P.pat_start, 1, 0)
        pg.addWidget(P.pat_len, 1, 1)
        pg.addWidget(P.pat_gap0, 2, 0)
        pg.addWidget(P.pat_gap1, 2, 1)
        pg.addWidget(P.pat_btn, 3, 0, 1, 2)
        tl_.addLayout(pg)
        self.right = QtWidgets.QTabWidget()
        self.right.addTab(insp, '고른 막대')
        self.right.addTab(pre, '프리셋')
        self.right.addTab(tab, '숫자 표')
        self.right.setMinimumWidth(360)

        # 아래: 타임라인
        self.tl_tabs = QtWidgets.QTabBar()
        for k in TL.TL_KEYS:
            self.tl_tabs.addTab(TL.TL_NAMES[k])
        self.tl_tabs.setExpanding(False)
        self.tl_tabs.setCurrentIndex(P.pick.currentIndex())
        self.tl_tabs.currentChanged.connect(P.pick.setCurrentIndex)
        P.pick.currentIndexChanged.connect(lambda i: self.tl_tabs.setCurrentIndex(i))
        head = QtWidgets.QHBoxLayout()
        head.setContentsMargins(10, 6, 10, 6)
        head.setSpacing(8)
        self.tc = QtWidgets.QLabel('0.0')
        self.tc.setObjectName('timecode')
        self.tc.setMinimumWidth(110)
        self.tc.setToolTip('재생 위치 (영상 기준 초)')
        head.addWidget(self.tc)
        self.home_btn = QtWidgets.QPushButton('⏮')
        self.home_btn.setToolTip('처음으로')
        self.home_btn.clicked.connect(lambda: P.on_seek(0.0))
        self.play_btn = QtWidgets.QPushButton('▶ 미리보기')
        self.play_btn.setMinimumWidth(96)
        self.play_btn.setToolTip('영상만 틀어 보며 막대를 맞춰 봄. 줄조명에는 안 보냄 (스페이스바)')
        self.play_btn.clicked.connect(self.toggle_preview)
        head.addWidget(self.home_btn)
        head.addWidget(self.play_btn)
        head.addSpacing(14)
        lab = QtWidgets.QLabel('효과')
        lab.setObjectName('dim')
        lab.setToolTip('누르면 재생 위치에 새 막대 · 막대 위에 끌어 놓으면 그 막대를 바꿈')
        head.addWidget(lab)
        self.palette = []
        for k, name, col, d in SL.FX:
            b = SL.PaletteButton(k)
            b.insert.connect(lambda key: P.track.insert(P.track.playhead, key))
            head.addWidget(b)
            self.palette.append(b)
        head.addStretch(1)
        head.addWidget(QtWidgets.QLabel('길이'))
        P.len_spin.setFixedWidth(84)
        P.len_spin.editingFinished.connect(self._len_loop)
        head.addWidget(P.len_spin)
        P.loop_box.setText('되풀이')
        P.loop_box.clicked.connect(self._len_loop)
        head.addWidget(P.loop_box)
        head.addSpacing(10)
        head.addWidget(QtWidgets.QLabel('확대'))
        self.zoom = QtWidgets.QSlider(Qt.Horizontal)
        self.zoom.setRange(0, 100)
        self.zoom.setFixedWidth(110)
        self.zoom.valueChanged.connect(lambda v: P.track.set_zoom(None if v == 0 else P.track.fit_pps() * (1 + v / 8.0)))
        head.addWidget(self.zoom)
        fit = QtWidgets.QPushButton('전체 보기')
        fit.clicked.connect(lambda: self.zoom.setValue(0))
        head.addWidget(fit)
        P.reset_btn.setToolTip('이 타임라인을 처음 초안으로 되돌림 (Ctrl+Z 로 취소)')
        head.addWidget(P.reset_btn)
        self.hbar = QtWidgets.QScrollBar(Qt.Horizontal)
        self.hbar.valueChanged.connect(lambda v: (setattr(P.track, 'sx', float(v)), P.track.update()))
        P.track.viewChanged.connect(self._hbar)
        tlp = QtWidgets.QWidget()
        tlp.setObjectName('panel')
        g = QtWidgets.QVBoxLayout(tlp)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(0)
        g.addWidget(self.tl_tabs)
        g.addLayout(head)
        g.addWidget(P.track)
        g.addWidget(self.hbar)

        top = QtWidgets.QSplitter(Qt.Horizontal)
        top.addWidget(self.center)
        top.addWidget(self.right)
        top.setStretchFactor(0, 1)
        top.setStretchFactor(1, 0)
        top.setSizes([1080, 400])
        main = QtWidgets.QSplitter(Qt.Vertical)
        main.addWidget(top)
        main.addWidget(tlp)
        main.setStretchFactor(0, 1)
        main.setStretchFactor(1, 0)
        self.stat = QtWidgets.QLabel()
        self.stat.setObjectName('dim')
        self.stat.setContentsMargins(10, 3, 10, 4)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(topw)
        lay.addWidget(main, 1)
        lay.addWidget(self.stat)

        for seq, fn in (('Space', self.toggle_preview), ('Ctrl+Z', P.undo), ('Ctrl+Y', lambda: P.undo(True)),
                        ('Ctrl+Shift+Z', lambda: P.undo(True)), ('Ctrl+T', P.hl_btn.click)):
            sc = QtGui.QShortcut(QtGui.QKeySequence(seq), self)
            sc.setContext(Qt.WindowShortcut)
            sc.activated.connect(fn)
        self.pv = None                  # 미리보기 재생 (시작 시계, 시작 위치)
        self.pv_timer = QtCore.QTimer(self)
        self.pv_timer.setInterval(33)
        self.pv_timer.timeout.connect(self.preview_tick)
        P.load_table()
        self.show_pos(0.0)

        self.refresh_ports()
        self.refresh_rows()
        self.on_state(False, '')
        QtCore.QTimer.singleShot(300, self.auto_connect)

    # ---- 재생 위치 · 미리보기
    def _len_loop(self):
        P = self.tl_panel
        P.remember()
        P.apply_table()
        P.load_table()
        TL.save_timelines(P.timelines)

    def show_pos(self, t, seek=False):
        P = self.tl_panel
        tr = P.track
        tr.playhead = t
        if not seek:
            tr.follow(t)
        tr.update()
        self.tc.setText('%.1f' % (t - tr.video_at))
        if tr.sim is not None:
            k = min(len(tr.sim[0]) - 1, max(0, int(t / TL.SIM_DT)))
            self.lamp.set_ab(float(tr.sim[1][k]), float(tr.sim[2][k]))
        if seek and self.pv:
            self.pv = (time.monotonic(), t)
            tl = P.timelines[P.shown]
            if P.video and tl.get('video') and t >= tl.get('video_at', 0.0):
                P.video.player.play()

    def toggle_preview(self):
        P = self.tl_panel
        if self.pv:
            self.pv = None
            self.pv_timer.stop()
            if P.video:
                P.video.player.pause()
            self.play_btn.setText('\u25b6 미리보기')
            return
        if P.player.current:
            self.note('줄조명으로 내보내는 중에는 미리보기를 못 함 (멈춤 뒤에)')
            return
        t = P.track.playhead if P.track.playhead < P.track.length() - 0.2 else 0.0
        self.pv = (time.monotonic(), t)
        self.play_btn.setText('\u275a\u275a 멈춤')
        tl = P.timelines[P.shown]
        if P.video and tl.get('video'):
            P.video.preview(TL.video_path(tl), t - tl.get('video_at', 0.0))
            if t >= tl.get('video_at', 0.0):
                P.video.player.play()
        self.pv_timer.start()

    def preview_tick(self):
        P = self.tl_panel
        tl = P.timelines[P.shown]
        c0, t0 = self.pv
        t = t0 + time.monotonic() - c0
        at = tl.get('video_at', 0.0)
        if P.video and tl.get('video'):
            playing = P.video.player.playbackState() == QtMultimedia.QMediaPlayer.PlayingState
            if t >= at and not playing and t - at < TL.VIDEO_LEN - 0.3:
                P.video.player.play()
            elif playing and P.video.pos() > 0.05:
                t = at + P.video.pos()          # 영상 위치를 따라감
                self.pv = (time.monotonic() - (t - t0), t0)
        if t >= P.track.length():
            self.toggle_preview()
            return
        self.show_pos(t)

    def _hbar(self):
        tr = self.tl_panel.track
        mx = int(max(0.0, tr.content_w() - tr.width()))
        self.hbar.blockSignals(True)
        self.hbar.setRange(0, mx)
        self.hbar.setPageStep(max(1, tr.width()))
        self.hbar.setValue(int(tr.sx))
        self.hbar.blockSignals(False)
        self.hbar.setVisible(mx > 0)

    USB_SERIAL = ('CH340', 'CH341', 'CH910', 'CH343', 'CP210', 'USB-SERIAL', 'USB SERIAL', 'USB 직렬', 'UART')

    def auto_connect(self):
        """켜질 때 중계 보드를 찾아 연결. USB 시리얼 포트를 하나씩 열어 보드가 답하는 포트에 붙는다.
        COM27 은 푸빌라 손 보드라 절대 안 건드림. 블루투스 포트는 열 때 오래 걸려 뺌."""
        if self.bridge.ser is not None or os.environ.get('IR_BRIDGE_NO_AUTOCONNECT'):
            return
        first, rest = [], []
        for i in range(self.port_box.count()):
            dev, text = self.port_box.itemData(i), self.port_box.itemText(i).upper()
            if dev == 'COM27' or 'BLUETOOTH' in text or '블루투스' in text:
                continue
            (first if any(k in text for k in self.USB_SERIAL) else rest).append(i)
        self.auto_queue = first + rest
        self._auto_next()

    def _auto_next(self):
        while getattr(self, 'auto_queue', None):
            i = self.auto_queue.pop(0)
            self.port_box.setCurrentIndex(i)
            if self.bridge.open(self.port_box.itemData(i)):
                return
        self.auto_queue = None

    def on_checked(self, ok):
        if ok:
            self.auto_queue = None
            self.status.setText('보드 연결됨 (%s)' % self.bridge.port)
            return
        port = self.bridge.port
        if getattr(self, 'auto_queue', None):          # 자동 찾기 중이면 다음 포트로
            self.bridge.close()
            self._auto_next()
            return
        self.status.setText('%s 는 열렸지만 중계 보드가 답하지 않음 - 다른 포트를 고르거나 보드 USB 를 다시 꽂으세요' % port)

    # ---- 포트
    def refresh_ports(self):
        self.port_box.clear()
        for p in sorted(serial.tools.list_ports.comports(), key=lambda x: x.device):
            self.port_box.addItem('%s  %s' % (p.device, p.description), p.device)

    def toggle_connect(self):
        self.auto_queue = None          # 손으로 고르면 자동 찾기 그만
        if self.bridge.ser is not None:
            self.bridge.close()
        elif self.port_box.currentData():
            self.bridge.open(self.port_box.currentData())

    def on_state(self, ok, text):
        self.connect_btn.setText('끊기' if ok else '연결')
        if ok:
            self.status.setText('%s 열림, 보드 확인 중' % text)
        else:
            self.status.setText(text or '연결 안 됨')
            self.learning = None
        self.refresh_rows()

    # ---- 배우기 / 보내기
    def start_learn(self, key):
        self.learning = None if self.learning == key else key
        self.refresh_rows()
        if self.learning:
            self.note('"%s" 배우는 중: 리모컨을 수신 모듈에 대고 그 버튼을 한 번 누르세요.' % self.button_name(key))

    def code_for(self, key):
        return self.codes.get(key) or standard_code(key)

    def send_action(self, key, quiet=False):
        code = self.code_for(key)
        if not code:
            return False
        ok = self.bridge.send(command_for(code))
        if ok and not quiet:
            self.note('보냄: %s' % self.button_name(key))
        return ok

    def on_line(self, text):
        if text.startswith('OK IRBRIDGE'):
            return                      # 연결 표시는 on_checked 가 함
        if text.startswith('IR '):
            code = parse_ir_line(text)
            if code is None:
                self.note('읽지 못한 신호: %s' % text[:80])
                return
            code = tidy_code(code)
            if self.learning:
                key, self.learning = self.learning, None
                self.codes[key] = code
                save_codes(self.codes)
                self.note('"%s" 저장: %s' % (self.button_name(key), self.code_text(code)))
                self.refresh_rows()
            else:
                self.note('받은 신호: %s' % self.code_text(code))
            return
        if text.startswith('ERR'):
            self.note('보드 오류: %s' % text)

    # ---- 화면
    @staticmethod
    def button_name(key):
        return next(b for k, b, _ in ACTIONS if k == key)

    @staticmethod
    def code_text(code):
        if code.get('type', -1) > 0:
            return '%s %s (%d비트)' % (code.get('name', ''), code['value'], code['bits'])
        return '종류 모름, 읽은 그대로 %d마디' % len(code.get('raw', []))

    def refresh_rows(self):
        connected = self.bridge.ser is not None
        for key, (code_lab, learn_btn, send_btn) in self.rows.items():
            code = self.codes.get(key)
            table = None if code else standard_code(key)
            code_lab.setText(self.code_text(code) if code else ('표 값 %s (안 배움)' % table['value'] if table else '아직 안 배움'))
            code_lab.setStyleSheet('' if code else 'color: gray;')
            learn_btn.setText('취소' if self.learning == key else '배우기')
            learn_btn.setEnabled(connected and (self.learning in (None, key)))
            send_btn.setEnabled(connected and bool(code or table) and self.learning is None)
        if hasattr(self, 'tl_panel'):
            self.tl_panel.refresh_buttons()

    def note(self, text):
        self.log.appendPlainText('%s  %s' % (time.strftime('%H:%M:%S'), text))
        if hasattr(self, 'stat'):
            self.stat.setText(text)


def main():
    app = QtWidgets.QApplication(sys.argv)
    import uistyle
    uistyle.apply_style(app)
    w = Window()
    w.resize(1500, 940)
    w.show()
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
