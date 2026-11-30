# -*- coding: utf-8 -*-
"""폼포 태그 자동 재생 점검 (보드 없이, 화면 없이, 가짜 브리지로). 실행: python check_tag_auto.py"""
import asyncio
import json
import os
import shutil
import sys
import tempfile
import threading
import time

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ['IR_BRIDGE_NO_AUTOCONNECT'] = '1'
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import websockets
from PySide6 import QtWidgets

import ir_editor as E

PORT = 18767                                   # 진짜 브리지(8767)와 안 겹치게
tmp = tempfile.mkdtemp()
E.SHOW_PATH = os.path.join(tmp, 'show.json')
shutil.copy(os.path.join(HERE, 'show.json'), E.SHOW_PATH)     # 지금 쓰는 연출 그대로 (원본은 안 건드림)
fails = []


def check(name, ok):
    print(('OK   ' if ok else 'FAIL ') + name)
    if not ok:
        fails.append(name)


# ---- 가짜 푸빌라 손 브리지
clients, loop = set(), asyncio.new_event_loop()


async def handler(ws, *_):
    clients.add(ws)
    try:
        await ws.wait_closed()
    finally:
        clients.discard(ws)


def serve():
    asyncio.set_event_loop(loop)

    async def main():
        async with websockets.serve(handler, 'localhost', PORT):
            await asyncio.Future()
    loop.run_until_complete(main())


threading.Thread(target=serve, daemon=True).start()


def push(ev):
    for c in list(clients):
        asyncio.run_coroutine_threadsafe(c.send(json.dumps(ev)), loop)


app = QtWidgets.QApplication([])


def pump(sec):
    end = time.time() + sec
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


w = E.Editor()
sent = []
w.video = None                                  # 영상이 재생 시각을 끌고 가면 시계 넘기기 시험이 안 됨 (영상 맞춤은 check_editor 몫)
w.bridge.ser = type('FakeSerial', (), {'close': lambda self: None})()     # 보드가 붙은 척
w.remote.send_action = lambda k, quiet=False: sent.append(k) or True
w.tag_url.setText('ws://localhost:%d' % PORT)
w.tag_settings()
check('처음엔 자동 꺼짐, 아무것도 안 돎', not w.auto_box.isChecked() and w.player.current is None)
w.auto_box.setChecked(True)
pump(1.5)
check('자동 켜면 앰비언트 한 번 보냄 (켜기 + 페이드)', sent[-2:] == ['on', 'fade'])
check('브리지에 붙음', w.tags.ok and len(clients) == 1)
check('설정이 저장됨', json.load(open(E.SHOW_PATH, encoding='utf-8'))['tag']['auto'] is True)

push({'type': 'tag_on', 'epc': 'E2801170000002110B3C95F0', 'rssi': -30})
pump(0.5)
check('태그 올림 -> 하이라이트 바로 시작', w.player.current == 'highlight' and w.player.after == 'ambient')
t_hl = w.player.t0
push({'type': 'tag_off', 'epc': 'E2801170000002110B3C95F0'})
push({'type': 'tag_on', 'epc': 'E2801170000002110B3C95F1', 'rssi': -25})
pump(0.5)
check('하이라이트 도는 중 다른 태그는 무시 (처음부터 다시 안 함)', w.player.current == 'highlight' and w.player.t0 == t_hl)

# 하이라이트 끝난 것처럼 시계를 넘김
w.player.t0 -= w.player.timelines['highlight']['length'] + 1
w.player.index = len(w.player.flat)
n0 = len(sent)
pump(1.5)
check('하이라이트 끝나면 앰비언트로 (페이드 한 번)', w.player.current != 'highlight' and 'fade' in sent[n0:])

w.tag_rssi.setValue(-35)
push({'type': 'tag_on', 'epc': 'E2801170000002110B3C9999', 'rssi': -50})
pump(0.5)
check('약한 태그(-50 < -35)는 무시', w.player.current != 'highlight')
push({'type': 'tag_on', 'epc': 'E2801170000002110B3C9999', 'rssi': -28})
pump(0.5)
check('센 태그(-28)는 하이라이트', w.player.current == 'highlight')

w.auto_box.setChecked(False)
w.stop()
push({'type': 'tag_on', 'epc': 'E2801170000002110B3C95F0', 'rssi': -20})
pump(0.5)
check('자동 끄면 태그 와도 안 돎', w.player.current is None and not w.tags.ok)

w.auto_box.setChecked(True)
pump(1.0)
loop.call_soon_threadsafe(lambda: [asyncio.ensure_future(c.close()) for c in list(clients)])
pump(1.0)
check('브리지 끊기면 표시', not w.tags.ok and '연결 안 됨' in w.tag_lab.text())
pump(3.5)
check('3초 뒤 다시 붙음', w.tags.ok)
check('보낸 리모컨 신호 있음', len(sent) > 0)
w.grab().save(os.path.join(tmp, 'auto.png'))
print('화면 그림:', os.path.join(tmp, 'auto.png'))
print('결과:', '모두 통과' if not fails else '실패 %d개' % len(fails))
w.close()
sys.stdout.flush()
os._exit(0 if not fails else 1)
