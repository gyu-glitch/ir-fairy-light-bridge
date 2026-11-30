# -*- coding: utf-8 -*-
"""보드 연결 점검 (보드 없이, 가짜 포트로). 실행: python check_board_link.py
  - 답 없는 포트를 먼저 열어도 다음 포트로 넘어가 중계 보드를 찾는지
  - 포트가 열려도 보드가 답하지 않으면 '연결됨' 이라고 하지 않는지
  - 보낸 신호마다 보드 답(OK SEND)을 세고, 답이 없으면 알려 주는지"""
import os
import sys
import time
from types import SimpleNamespace

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6 import QtWidgets

import ir_bridge_app as A
import ir_editor as E

fails = []


def check(name, ok):
    print(('OK   ' if ok else 'FAIL ') + name)
    if not ok:
        fails.append(name)


class FakePort:
    """BOARD = 중계 보드처럼 답함, DEAD = 열리기만 하고 아무 답 없음 (다른 장치·멈춘 보드)."""
    kinds = {}
    opened = []

    def __init__(self):
        self.port, self.out, self.dtr, self.rts = None, b'', True, True

    def open(self):
        self.kind = self.kinds[self.port]
        FakePort.opened.append((self.port, self.dtr, self.rts))

    def write(self, data):
        if self.kind != 'BOARD':
            return len(data)
        for line in data.decode().splitlines():
            if line == 'ID':
                self.out += b'OK IRBRIDGE 1\r\n'
            elif line.startswith('SEND'):
                self.out += b'OK SEND\r\n'
        return len(data)

    def read(self, n):
        d, self.out = self.out[:n], self.out[n:]
        return d

    def close(self):
        pass


A.serial.Serial = FakePort
ports = [SimpleNamespace(device='COM3', description='USB-SERIAL CH340'),
         SimpleNamespace(device='COM5', description='USB-SERIAL CH340'),
         SimpleNamespace(device='COM27', description='USB-SERIAL CH340'),
         SimpleNamespace(device='COM9', description='Bluetooth 링크를 통한 표준 직렬')]
A.serial.tools.list_ports.comports = lambda: ports
FakePort.kinds = {'COM3': 'DEAD', 'COM5': 'BOARD', 'COM27': 'BOARD', 'COM9': 'BOARD'}
A.Bridge.ID_WAIT = 1.0          # 점검은 빨리
E.SHOW_PATH = os.path.join(os.environ.get('TEMP', '.'), 'check_board_link_show.json')

app = QtWidgets.QApplication([])


def pump(sec):
    end = time.time() + sec
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


w = E.Editor()
w.remote.auto_connect()
pump(0.6)
check('답 없는 포트(COM3)를 연 동안은 연결됨이라 하지 않음', w.bridge.port == 'COM3' and '연결됨' not in w.board_lab.text())
pump(2.5)
check('답 없는 포트를 지나 중계 보드(COM5)에 붙음', w.bridge.port == 'COM5' and w.bridge.alive and '보드 연결됨' in w.board_lab.text())
check('COM27(푸빌라 손)·블루투스 포트는 안 열어 봄', [p for p, *_ in FakePort.opened] == ['COM3', 'COM5'])
check('DTR·RTS 를 내린 채로 엶 (보드 리셋에 안 붙잡히게)', all(not d and not r for _, d, r in FakePort.opened))

w.send_preset('fade')
pump(0.8)
check('프리셋 보내면 보드 답 두 개 (켜기 + 페이드)', w.bridge.sent_ok == 2 and '보낸 신호 2개 확인' in w.board_lab.text())

# 보드가 중간에 멈춘 경우: 포트는 열려 있는데 답이 없음
w.bridge.ser.kind = 'DEAD'
w.send_preset('flash')
pump(2.2)
check('답이 없으면 안 나갔을 수 있다고 알림', '보드가 답하지 않음' in w.now_lab.text())

# 손으로 답 없는 포트를 고르면
FakePort.kinds['COM5'] = 'DEAD'
w.bridge.close()
w.remote.toggle_connect()
pump(1.5)
check('손으로 연 포트가 답 없으면 그렇게 표시', '응답 없음' in w.board_lab.text() and '답하지 않음' in w.now_lab.text())
w2 = w.minimumSizeHint().width()
w.now_lab.setText('아주 긴 글 ' * 40)
w.board_lab.setText('아주 긴 글 ' * 20)
check('상태 글이 길어도 창이 넓어지지 않음 (노트북 화면 1366 맞춤 유지)', w.minimumSizeHint().width() <= w2)

print('결과:', '모두 통과' if not fails else '실패 %d개' % len(fails))
w.close()
sys.stdout.flush()
os._exit(0 if not fails else 1)
