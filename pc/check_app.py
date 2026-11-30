# -*- coding: utf-8 -*-
"""보드 없이 점검: 줄 풀기, 명령 만들기, 화면에서 배우기 -> 저장 -> 보내기 흐름 (가짜 포트 사용)."""
import json
import os
import sys
import tempfile

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ['IR_BRIDGE_NO_AUTOCONNECT'] = '1'
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ir_bridge_app as A
from PySide6 import QtWidgets

fails = []


def check(name, cond):
    print(('OK   ' if cond else 'FAIL ') + name)
    if not cond:
        fails.append(name)


# 1) 보드가 보내는 줄 풀기
c = A.parse_ir_line('IR 3 NEC F720DF 32 RAW 38 9000,4500,560,560,560,1690')
check('알려진 신호 줄 풀기', c == {'type': 3, 'name': 'NEC', 'value': 'F720DF', 'bits': 32, 'khz': 38, 'raw': [9000, 4500, 560, 560, 560, 1690]})
u = A.parse_ir_line('IR -1 UNKNOWN 1A2B 0 RAW 38 300,900,300,900')
check('모르는 신호 줄 풀기', u is not None and u['type'] == -1 and u['raw'] == [300, 900, 300, 900])
check('잘못된 줄은 버림', A.parse_ir_line('IR 3 NEC') is None and A.parse_ir_line('OK SEND') is None)

# 2) 보낼 명령 만들기
check('알려진 신호는 값으로 보냄', A.command_for(c) == 'SEND 3 F720DF 32 0')
check('모르는 신호는 읽은 그대로 보냄', A.command_for(u) == 'RAW 38 300,900,300,900')

# 2-1) 다리 두 개 수광 부품으로 실제 읽힌 신호(11/24, 켜진 구간이 길게 읽힘)를 NEC 로 풀기
REAL = [9412, 4084, 994, 136, 994, 136, 992, 136, 992, 138, 992, 136, 992, 138, 992, 138, 992, 138, 992, 1240, 994, 1240,
        994, 1240, 996, 1238, 996, 134, 994, 1240, 996, 1238, 994, 1240, 996, 134, 996, 1240, 988, 140, 996, 1238, 994, 136,
        994, 136, 994, 136, 996, 134, 996, 1238, 994, 134, 996, 1238, 996, 134, 996, 1240, 996, 1240, 996, 1238, 996, 1236,
        998, 40572, 9426, 1816, 996]
check('늘어져 읽힌 신호를 NEC 값으로 풂', A.nec_from_raw(REAL) == 0x00F750AF)
t = A.tidy_code({'type': -1, 'name': 'UNKNOWN', 'value': '1C25205', 'bits': 36, 'khz': 38, 'raw': REAL})
check('풀린 신호는 NEC 로 보냄', A.command_for(t) == 'SEND 3 F750AF 32 0')
BROKEN = list(REAL); BROKEN[40] = 5000
check('깨진 신호는 NEC 로 안 바꿈', A.nec_from_raw(BROKEN) is None and A.nec_from_raw(REAL[:40]) is None)

# 3) 화면 흐름
tmp = os.path.join(tempfile.mkdtemp(), 'codes.json')
A.CODES_PATH = tmp
A.load_codes.__defaults__ = (tmp,)
A.save_codes.__defaults__ = (tmp,)
A.TL.TIMELINES_PATH = os.path.join(os.path.dirname(tmp), 'timelines.json')
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
w = A.Window()


class FakeSerial:
    def __init__(self):
        self.sent = []

    def write(self, b):
        self.sent.append(b.decode('ascii'))

    def read(self, n):
        return b''

    def close(self):
        pass


fake = FakeSerial()
w.bridge.ser = fake
w.on_state(True, 'COMx')
label, learn_btn, send_btn = w.rows['l1']
check('안 배운 버튼은 표 값으로 보내기 열림', send_btn.isEnabled() and learn_btn.isEnabled() and label.text().startswith('표 값 F720DF'))
w.start_learn('l1')
check('배우는 동안 다른 줄 배우기 잠김', not w.rows['l2'][1].isEnabled())
w.on_line('IR 3 NEC F720DF 32 RAW 38 9000,4500,560,560')
check('받은 신호가 그 버튼에 저장됨', w.codes.get('l1', {}).get('value') == 'F720DF' and w.learning is None)
check('파일에 저장됨', json.load(open(tmp, encoding='utf-8'))['l1']['bits'] == 32)
check('배운 뒤 보내기 열림', send_btn.isEnabled())
w.send_action('l1')
check('보내기 누르면 보드로 명령이 나감', fake.sent == ['SEND 3 F720DF 32 0\n'])
w.on_line('IR 3 NEC F7A05F 32 RAW 38 9000,4500')
check('배우는 중이 아니면 저장 안 함', w.codes['l1']['value'] == 'F720DF')
w.bridge.ser = None
w.on_state(False, '')
check('끊기면 보내기 잠김', not send_btn.isEnabled())
check('버튼 줄 수', len(w.rows) == len(A.ACTIONS))

# 4) 타임라인
TL = A.TL
keys = [k for k, _, _ in A.ACTIONS]
d = TL.load_timelines(keys)
check('초안 타임라인 두 개가 있고 모르는 버튼이 없음', all(len(d[k]['steps']) == len(TL.default_timelines()[k]['steps']) for k in TL.TL_KEYS))
check('초안 줄이 시각 순서이고 길이 안에 있음', all(d[k]['steps'] == sorted(d[k]['steps'], key=lambda r: r[0]) and d[k]['steps'][-1][0] < d[k]['length'] for k in TL.TL_KEYS))
fl = TL.expand(d['highlight'])
fx = TL.expand({'steps': [[0.0, 'l1', '', 1, 0], [0.2, 'bright_up', '', 10, 1.5]]})
check('여러 번 누르는 줄이 풀리고 서로 0.09초 이상 떨어져 있음', len(fx) == 11 and min(b[0] - a[0] for a, b in zip(fx, fx[1:])) >= TL.MIN_GAP and min(b[0] - a[0] for a, b in zip(fl, fl[1:])) >= TL.MIN_GAP)
check('초안은 색 버튼 중간 단계·밝기 버튼을 쓰지 않음', not any(r[1] in ('a1', 'a2', 'a3', 'a4', 'b1', 'b2', 'orange', 'yellow', 'bright_up', 'bright_down') for k in TL.TL_KEYS for r in TL.expand(d[k])))
r3 = TL.expand({'steps': [[1.0, 'bright_up', 'x', 3, 1.0]]})
check('3번을 1초에 나눠 누름', [r[0] for r in r3] == [1.0, 1.5, 2.0] and [r[3] for r in r3] == [True, False, False])
check('초안에 번쩍이는 연출 없음', not any(s_[1] in ('flash', 'strobe') for k in TL.TL_KEYS for s_ in d[k]['steps']))
check('모든 버튼에 보낼 값이 있음', all(A.standard_code(k) for k in keys))
c2 = TL.clean_timeline({'length': 3, 'loop': 1, 'steps': [[5, 'both', 'x'], [1, 'nope', ''], ['bad'], [2.004, 'l1']]}, keys)
check('깨진 줄·모르는 버튼은 버리고 길이를 늘림', c2 == {'length': 5.5, 'loop': True, 'steps': [[2.0, 'l1', '', 1, 0.0], [5.0, 'both', 'x', 1, 0.0]]})

now = [0.0]
sent = []
pl = TL.TimelinePlayer(lambda key: sent.append((round(now[0], 2), key)) or True, lambda: now[0])
pl.timelines = {'ambient': {'length': 2.0, 'loop': True, 'steps': [[0.0, 'on', ''], [0.05, 'fade', '']]},
                'highlight': {'length': 1.0, 'loop': False, 'steps': [[0.0, 'blue', ''], [0.5, 'both', '']]}}


def run(seconds):
    end = now[0] + seconds
    while now[0] < end - 1e-9:
        pl.tick()
        now[0] = round(now[0] + 0.02, 4)


pl.play('highlight', 'ambient')
run(0.9)
check('하이라이트 줄이 제시각에 나감', sent == [(0.0, 'blue'), (0.5, 'both')])
run(0.4)
check('하이라이트가 끝나면 앰비언트로 넘어감', pl.current == 'ambient' and sent[2][1] == 'on' and sent[3][1] == 'fade')
check('붙어 있는 줄은 간격을 두고 나감', round(sent[3][0] - sent[2][0], 2) >= TL.MIN_GAP)
n = len(sent)
run(2.2)
check('앰비언트는 반복', pl.current == 'ambient' and len(sent) == n + 2)
pl.stop()
run(1.0)
check('멈추면 더 안 나감', len(sent) == n + 2 and pl.current is None)
pl.timelines['highlight']['loop'] = False
pl.play('highlight')
run(1.5)
check('돌아갈 곳이 없으면 끝나고 멈춤', pl.current is None)

# 5) 타임라인 화면
w.bridge.ser = fake
w.on_state(True, 'COMx')
fake.sent.clear()
panel = w.tl_panel
check('연결되면 내보내기 버튼 열림', panel.amb_btn.isEnabled() and panel.hl_btn.isEnabled())
check('표에 하이라이트 줄이 다 뜸', panel.table.rowCount() == len(d['highlight']['steps']))
clock = [100.0]
panel.player.clock = lambda: clock[0]
panel.hl_btn.click()
panel.timer.stop()                      # 점검에서는 시계를 손으로 돌림
for _ in range(40):
    panel.on_tick()
    clock[0] += 0.02
check('하이라이트(영상 맞춤) 버튼을 누르면 켜기가 바로 보드로 나감', fake.sent[:1] == ['SEND 3 F7C03F 32 0\n'])
hk_ = [r[1] for r in d['highlight']['steps']]
check('영상 맞춤 하이라이트: 켜기 다음은 FADE 세 번뿐 (어두워지는 건 전부 서서히, 다시 걸기 최소)', hk_ == ['on', 'fade', 'fade', 'fade'])
check('영상 맞춤 하이라이트: FADE 는 전부 B 가 꺼진 뒤(17.8초 이상 간격)', all(b - a >= 17.8 for a, b in zip([r[0] for r in d['highlight']['steps'][1:]], [r[0] for r in d['highlight']['steps'][2:]])))
panel.pick.setCurrentIndex(0)
check('타임라인을 바꾸면 표도 바뀜', panel.table.rowCount() == len(d['ambient']['steps']))
panel.add_row()
panel.save()
saved = json.load(open(A.TL.TIMELINES_PATH, encoding='utf-8'))
check('줄을 추가해 저장하면 파일에 남음', len(saved['ambient']['steps']) == len(d['ambient']['steps']) + 1 and len(saved['highlight']['steps']) == len(d['highlight']['steps']))
panel.stop_btn.click()
check('프리셋이 모두 쓸 수 있는 모양', all(TL.clean_timeline(p_['tl'], keys)['steps'] for p_ in TL.PRESETS))
check('프리셋 줄 간격이 모두 점멸기가 따라오는 0.25초 이상', all(b[0] - a[0] >= TL.FAST_GAP - 1e-9 for p_ in TL.PRESETS for a, b in zip(p_['tl']['steps'], p_['tl']['steps'][1:])))
check('프리셋에 번쩍이는 내장 연출·밝기 버튼 없음', not any(r[1] in ('flash', 'strobe', 'bright_up', 'bright_down') for p_ in TL.PRESETS for r in p_['tl']['steps']))

def fade_gaps_ok(tl):
    """FADE 다시 걸기 간격이 'A 에 머물기'(2.5초 이하) 아니면 '서서히 교차'(18.6초 이상)인지. 정지 버튼이 끼면 거기서 끊어 셈. 반복이면 이음매까지."""
    st = TL.expand(tl)
    fades, ok = [], True
    for r in st:
        if r[1] == 'fade':
            if fades and not (r[0] - fades[-1] <= 2.5 + 1e-6 or r[0] - fades[-1] >= TL.CROSS_MIN - 1e-6):
                ok = False
            fades.append(r[0])
        elif r[1] not in ('on', 'off'):
            fades = []
    if tl['loop'] and all(r[1] == 'fade' for r in st) and len(st) >= 1:
        g = tl['length'] - st[-1][0] + st[0][0]
        ok = ok and (g <= 2.5 + 1e-6 or g >= TL.CROSS_MIN - 1e-6)
    return ok


check('프리셋의 FADE 다시 걸기는 B 가 켜져 있을 때 걸리지 않음(툭 끊김 없음)', all(fade_gaps_ok(p_['tl']) for p_ in TL.PRESETS))
check('A 에 머물기 패턴은 2.5초보다 벌어지지 않음',
      all(b[0] - a[0] <= 2.5 + 1e-6 for rr in [TL.pattern_rows('A 에 머물기 (FADE 2초마다)', 0.0, 10.0, 5.0)] for a, b in zip(rr, rr[1:])))
check('서서히 교차 패턴은 18.6초보다 좁아지지 않음',
      all(b[0] - a[0] >= TL.CROSS_MIN - 1e-6 for rr in [TL.pattern_rows('서서히 교차 반복 (FADE 다시 걸기)', 0.0, 60.0, 5.0)] for a, b in zip(rr, rr[1:])))
# B 가 켜져 있을 동안(FADE 건 뒤 3~18초)은 하이라이트로 넘어가지 않고 기다림
now2 = [0.0]; sent2 = []
p2 = TL.TimelinePlayer(lambda key: sent2.append((round(now2[0], 2), key)) or True, lambda: now2[0])
p2.timelines = {'ambient': {'length': 60.0, 'loop': True, 'steps': [[0.0, 'fade', '', 1, 0]]},
                'highlight': {'length': 1.0, 'loop': False, 'steps': [[0.0, 'on', '', 1, 0], [0.3, 'fade', '', 1, 0]]}}
p2.play('ambient')
p2.tick()
now2[0] = 5.0
p2.play_smooth('highlight', 'ambient')
while now2[0] < 30:
    p2.tick(); now2[0] = round(now2[0] + 0.02, 2)
hs = [s for s in sent2 if s[1] == 'on']
check('B 가 켜져 있을 때 누른 하이라이트는 B 가 다 꺼진 뒤(18.3초) 시작', p2.pending is None and hs and 18.2 <= hs[0][0] <= 18.5)
now2[0] = 100.0; sent2.clear()
p2.play('ambient'); p2.tick(); now2[0] = 101.0
p2.play_smooth('highlight', 'ambient'); p2.tick()
check('A 만일 때 누른 하이라이트는 바로 시작', sent2[-1] == (101.0, 'on'))
# 영상 맞춤 하이라이트: B 가 켜져 있어도 기다리지 않고 바로, 영상 정보는 표를 거쳐도 남음
vt_ = TL.clean_timeline(TL.video_timeline(), [k for k, _, _ in A.ACTIONS])
check('영상 맞춤 하이라이트에 영상 파일이 있음', os.path.exists(TL.video_path(vt_)) and vt_['video_at'] == TL.VIDEO_PRE)
p2.timelines['vid'] = vt_
now2[0] = 200.0; sent2.clear()
p2.play('ambient'); p2.tick(); now2[0] = 205.0
p2.play_smooth('vid', 'ambient'); p2.tick()
check('영상 맞춤 하이라이트도 B 가 켜져 있으면 B 가 가라앉은 뒤 시작 (툭 꺼짐 없게)', p2.current == 'ambient' and p2.pending and p2.pending[0] == 'vid')
p2.stop()
check('영상 맞춤 하이라이트는 영상 끝 뒤 A 만으로 끝남', vt_['length'] >= TL.VIDEO_PRE + TL.VIDEO_LEN and vt_['steps'][-1][1] == 'fade' and vt_['length'] - vt_['steps'][-1][0] >= 17.8)
panel.apply_table()
check('표를 거쳐도 하이라이트의 영상 정보가 남음', panel.timelines['highlight'].get('video') == TL.VIDEO_FILE)
pr_ = TL.pattern_rows('좌우 교대', 2.0, 6.0, 1.0, 0.25)
gp_ = [b[0] - a[0] for a, b in zip(pr_, pr_[1:])]
check('패턴이 점점 빨라지고 0.25초 아래로는 안 내려감', gp_[0] > gp_[-1] and min(gp_) >= TL.FAST_GAP - 1e-9 and pr_[0][0] == 2.0 and pr_[-1][0] < 8.0)
pb_ = TL.pattern_rows('양쪽 깜빡 (끄고 켜기)', 0.0, 2.0, 0.4)
check('깜빡 패턴은 켜기 -> 양쪽으로 시작하고 꺼진 채로 안 끝남', [r[1] for r in pb_[:3]] == ['on', 'both', 'off'] and pb_[-1][1] == 'on')
fake.sent.clear()
panel.preset_box.setCurrentIndex([p_['name'] for p_ in TL.PRESETS].index('순환 - 빠른 교차'))
panel.preview_btn.click()
panel.timer.stop()
panel.on_tick()
check('프리셋 바로 내보내기', fake.sent[:1] == ['SEND 3 F7C837 32 0\n'] and panel.player.current == 'preview')
panel.stop_btn.click()
i3 = [p_['name'] for p_ in TL.PRESETS].index('하이라이트 - 빠른 교차 세 번')
panel.preset_box.setCurrentIndex(i3)
panel.to_hl_btn.click()
check('프리셋을 하이라이트 자리에 넣음', panel.shown == 'highlight' and panel.table.rowCount() == 4 and panel.timelines['highlight']['length'] == 56.15)
n0 = panel.table.rowCount()
panel.pat_box.setCurrentText('좌우 교대')
panel.pat_start.setValue(60.0); panel.pat_len.setValue(3.0); panel.pat_gap0.setValue(0.5); panel.pat_gap1.setValue(0.5)
panel.pat_btn.click()
check('패턴을 표에 넣으면 줄이 늘고 길이도 늘어남', panel.table.rowCount() == n0 + 6 and panel.timelines['highlight']['length'] >= 63.0)
panel.save()
check('저장 파일에 미리보기는 안 들어감', set(json.load(open(A.TL.TIMELINES_PATH, encoding='utf-8'))) == {'ambient', 'highlight'})
w.bridge.ser = None
w.on_state(False, '')
check('끊기면 내보내기 버튼 잠김', not panel.amb_btn.isEnabled())
w.grab().save(os.path.join(os.path.dirname(tmp), 'app.png'))
print('화면 그림:', os.path.join(os.path.dirname(tmp), 'app.png'))

print('결과:', '모두 통과' if not fails else '실패 %d개' % len(fails))
sys.exit(1 if fails else 0)
