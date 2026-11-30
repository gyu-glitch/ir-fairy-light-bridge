# -*- coding: utf-8 -*-
"""편집기 점검 (보드 없이, 화면 없이). 실행: python check_editor.py"""
import os
import sys
import tempfile

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ['IR_BRIDGE_NO_AUTOCONNECT'] = '1'
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6 import QtCore, QtWidgets
from PySide6.QtCore import Qt, QPointF
from PySide6.QtTest import QTest

import ir_editor as E
import timeline as TL

tmp = tempfile.mkdtemp()
E.SHOW_PATH = os.path.join(tmp, 'show.json')
fails = []


def check(name, ok):
    print(('OK   ' if ok else 'FAIL ') + name)
    if not ok:
        fails.append(name)


import ir_bridge_app as A
check('리모컨 버튼 전부가 효과 블럭에 있음 (똑같은 버튼은 합침)', set(E.FX) | set(E.SAME_AS) == {a[0] for a in A.ACTIONS} and not set(E.FX) & set(E.SAME_AS))
# 프리셋: 1 페이드(앰비언트), 2 교차점멸(하이라이트), 3~ 옵션. 신호는 한 번만
check('프리셋 1 = 페이드(앰비언트), 2 = 교차점멸(하이라이트), 나머지 옵션',
      E.PRESETS[0][:3] == ('fade', '페이드', '앰비언트') and E.PRESETS[1][:3] == ('flash', '교차점멸', '하이라이트')
      and all(p[2] == '옵션' for p in E.PRESETS[2:]) and all(p[0] in E.FX for p in E.PRESETS))
d = E.default_show()['lanes']
check('기본: 하이라이트 = 교차점멸, 앰비언트 = 페이드', E.lane_preset(d['highlight']) == 'flash' and E.lane_preset(d['ambient']) == 'fade')
had = E.HAS_VIDEO
E.HAS_VIDEO = False
st = E.compile_lane(d['highlight'], 'highlight')
check('하이라이트 교차점멸 = 켜기 + FLASH 한 번, 30초 동안 (영상 없으면 영상 안 붙음)',
      [s[:2] for s in st['steps']] == [[0.0, 'on'], [0.3, 'flash']] and abs(st['length'] - 30.0) < 1e-6 and 'video' not in st)
E.HAS_VIDEO = had
st = E.compile_lane(d['ambient'], 'ambient')
check('앰비언트 페이드 = 켜기 + FADE 한 번만, 되풀이 안 함 (점멸기가 계속함)',
      [s[:2] for s in st['steps']] == [[0.0, 'on'], [0.3, 'fade']] and not st['loop'] and st['length'] <= 1.0)
for k, *_ in E.PRESETS:
    for lane in ('highlight', 'ambient'):
        st = E.compile_lane(E.preset_lane(k, lane), lane)
        sends = [s[1] for s in st['steps'] if s[1] != 'on']
        if sends != [k]:
            check('프리셋 %s (%s) 는 신호 한 번' % (k, lane), False)
check('모든 프리셋은 어느 줄에서든 신호 한 번', not any('신호 한 번' in f for f in fails))
st = E.compile_lane([{'fx': 'bright_down', 'start': 1.0, 'unit': 1.0, 'n': 3}], 'ambient')
check('밝기 - 3번 = 클립 시간마다 누름', [s[:2] for s in st['steps']] == [[0.7, 'on'], [1.0, 'bright_down'], [2.0, 'bright_down'], [3.0, 'bright_down']])
st = E.compile_lane([{'fx': 'on', 'start': 0.0, 'unit': 1.0, 'n': 1}, {'fx': 'flash', 'start': 1.0, 'unit': 1.0, 'n': 2}], 'ambient')
check('켜기 블럭 뒤엔 켜기를 또 안 넣음', [s[:2] for s in st['steps']] == [[0.0, 'on'], [1.0, 'flash']])
# 순서표로 바꾸기
check('FADE 한 단위 = 28초 (어두워진 뒤 다시 누름), 끊는 곳 4.7/14.7/17.6/28', E.default_show()['effects']['fade']['unit'] == 28.0 and [c for c, _ in E.CUTS['fade']] == [4.7, 14.7, 17.6, 28.0])
st = E.compile_lane([{'fx': 'fade', 'start': 0.0, 'unit': 28.0, 'n': 2, 'end': 17.6}], 'highlight')
check('FADE 2번(끝 B 만) = 켜기 + FADE 0.3초, 28초', [s[:2] for s in st['steps']] == [[0.0, 'on'], [0.3, 'fade'], [28.0, 'fade']] and E.blen({'unit': 28.0, 'n': 2, 'end': 17.6}) == 45.6)
if E.HAS_VIDEO:
    check('하이라이트 길이는 영상 길이 이상', st['length'] >= TL.VIDEO_LEN and st.get('video') and st.get('now'))
st = E.compile_lane([{'fx': 'l1', 'start': 2.0, 'unit': 1.0, 'n': 3}, {'fx': 'off', 'start': 5.0, 'unit': 1.0, 'n': 2},
                     {'fx': 'both', 'start': 7.0, 'unit': 1.0, 'n': 1}], 'ambient')
check('끔 뒤 블럭 앞에는 켜기가 0.3초 앞서 들어감', [s[:2] for s in st['steps']] == [[1.7, 'on'], [2.0, 'l1'], [5.0, 'off'], [6.7, 'on'], [7.0, 'both']])
check('앰비언트는 되풀이 안 함, 마지막 신호 보내면 끝', not st['loop'] and abs(st['length'] - 7.5) < 1e-6)

app = QtWidgets.QApplication([])
w = E.Editor()
w.resize(1500, 940)
w.show()
for _ in range(20):
    app.processEvents()
tl = w.tl
check('처음엔 기본 (하이라이트 교차점멸 / 앰비언트 페이드), 고르기 칸도 같음',
      w.role_box['highlight'].currentData() == 'flash' and w.role_box['ambient'].currentData() == 'fade')
sent = []
w.bridge.ser = object()
w.remote.send_action = lambda k, quiet=False: sent.append(k) or True
w.preset_btns['strobe'].click()
for _ in range(40):
    app.processEvents()
    QTest.qWait(10)
check('프리셋 4 단추 = 켜기 + STROBE 한 번', sent == ['on', 'strobe'])
w.use_preset('highlight', 'both')
check('하이라이트로 프리셋 5 고르면 그 줄이 전체 켜기 하나로', E.lane_preset(w.show_data['lanes']['highlight']) == 'both'
      and w.role_box['highlight'].currentData() == 'both')
w.undo()
check('되돌리면 교차점멸로', w.role_box['highlight'].currentData() == 'flash')
w.bridge.ser = None
for k in w.show_data['lanes']:
    w.show_data['lanes'][k].clear()
w.edited()
check('직접 고친 줄이면 고르기 칸 = 직접 고친 타임라인', w.role_box['ambient'].currentData() is None)
b1 = tl.place('highlight', 3.04, 'fade')
check('놓은 블럭 = 기본 클립 시간 x 최소 반복', b1['unit'] == 28.0 and b1['end'] == 28.0 and b1['n'] == 1 and abs(b1['start'] - 3.04) < 1e-6)
b2 = tl.place('highlight', 10.0, 'both')
check('다른 블럭 한가운데 놓으면 그 끝으로', abs(b2['start'] - 31.04) < 1e-6)
# 오른쪽 끝 잡고 늘리기: 단위로만
r = tl.brect('highlight', b1)
y = r.center().y()
x0 = r.right() - 2
QTest.mousePress(tl, Qt.LeftButton, Qt.NoModifier, QtCore.QPoint(int(x0), int(y)))
QTest.mouseMove(tl, QtCore.QPoint(int(x0 + 20 * tl.scale()), int(y)))
QTest.mouseRelease(tl, Qt.LeftButton, Qt.NoModifier, QtCore.QPoint(int(x0 + 20 * tl.scale()), int(y)))
check('끝 잡고 늘리면 끊는 곳으로만 (48초쯤 -> 28 + 17.6 = 45.6초, 끝 B 만)', b1['n'] == 2 and abs(b1['end'] - 17.6) < 1e-6 and abs(E.blen(b1) - 45.6) < 1e-6)
check('늘린 만큼 뒤 블럭이 밀림', abs(b2['start'] - (b1['start'] + 45.6)) < 1e-6)
QTest.mousePress(tl, Qt.LeftButton, Qt.NoModifier, QtCore.QPoint(int(tl.brect('highlight', b1).right() - 2), int(y)))
QTest.mouseMove(tl, QtCore.QPoint(int(tl.brect('highlight', b1).left() + 2), int(y)))
QTest.mouseRelease(tl, Qt.LeftButton, Qt.NoModifier, QtCore.QPoint(int(tl.brect('highlight', b1).left() + 2), int(y)))
check('가장 짧게 줄이면 첫 끊는 곳(4.7초 G 다 켜짐)', b1['n'] == 1 and abs(E.blen(b1) - 4.7) < 1e-6)
w.undo()
check('되돌리기', b1 not in w.show_data['lanes']['highlight'] or w.show_data['lanes']['highlight'][0]['n'] == 2)
check('고치면 바로 저장', os.path.exists(E.SHOW_PATH))
w.insp.set_fx('l1')
w.insp.unit.setValue(2.0)
check('효과 클립 시간을 바꾸면 다음에 놓는 블럭에 적용', tl.place('ambient', 0.0, 'l1')['unit'] == 2.0)
check('내보내기 버튼은 보드 없으면 잠김', not w.hl_btn.isEnabled())
w.grab().save(os.path.join(tmp, 'editor.png'))
print('화면 그림:', os.path.join(tmp, 'editor.png'))
print('결과:', '모두 통과' if not fails else '실패 %d개' % len(fails))
w.close()
