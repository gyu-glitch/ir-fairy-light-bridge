# -*- coding: utf-8 -*-
"""줄조명 하이라이트·앰비언트 편집기 (11/26 새로 짬)

  가운데 위   : 영상 (그대로)
  영상 아래   : 효과 블럭 - 리모컨으로 보낼 수 있는 효과. 누르면 오른쪽에 그 효과의 클립 시간·최소 반복 횟수,
                끌어서 아래 타임라인에 놓음
  오른쪽     : 효과 조절 (고른 블럭 / 고른 효과)
  아래       : 타임라인 두 줄 (하이라이트, 앰비언트). 블럭 좌우 끝을 잡고 늘리면 그 효과의 클립 시간 단위로만 늘어남

블럭 = 효과 하나를 '클립 시간 x 반복 횟수' 동안. 시작할 때 리모컨 신호를 보냄
  (서서히 교차는 반복마다 FADE 를 다시 보냄, 나머지는 시작할 때 한 번)
실행: pythonw ir_editor.py
"""
import json
import os
import sys
import time

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt, QPointF, QRectF

import ir_bridge_app as A
import tag_auto as TAG
import timeline as TL
import uistyle

HERE = os.path.dirname(os.path.abspath(__import__('sys').executable if getattr(__import__('sys'), 'frozen', False) else __file__))  # exe 로 묶으면 exe 옆
SHOW_PATH = os.path.join(HERE, 'show.json')
MIME = 'application/x-ir-block'
LANES = [('highlight', '하이라이트'), ('ambient', '앰비언트')]

# 리모컨 효과. 11/26 오후 지금 배선(초록 선 뺀 뒤)에서 카메라로 버튼마다 잰 결과로 씀
#   묶음 두 개: 'G 묶음' (G 버튼으로 켜지는 전구), 'B 묶음' (B 버튼으로 켜지는 전구). R 은 아무것도 안 켬
#   완전히 같은 버튼은 하나로 합침 (사용자 지시): G = 노랑, B = 남색 = 보라 = 자주 = 분홍 (카메라 값 차이 1 안쪽)
#   FADE (누른 뒤, 11/26 135초 기록): 어둠 0~3.5 / G 켜짐 3.5~4.7 / G 만 ~13.6 / B 켜짐 ~14.7 양쪽 ~16.6 / G 꺼짐 ~17.6 /
#     B 만 ~26.4 / B 꺼짐 ~27.7 어둠. 그 뒤 30초는 '어둠 -> 양쪽 켜짐 -> B 꺼짐 -> G 만 ...' 으로 조금 달라 정확한 되풀이는 60.2초
#   SMOOTH (11/26 72초 기록): 어둠 0~4.4 / G 켜짐 ~5.6 / G 만 ~14.4 / B 켜짐 ~15.5 양쪽 ~16.7 / G 꺼짐 ~17.7 / B 만 ~26.5 /
#     B 꺼짐 ~27.9 어둠 ~34.6, 30.2초마다 똑같이 되풀이  -> FADE 와 다름 (11/25 엔 초록이 L2 에 물려 같아 보였음)
#   FADE·SMOOTH 는 누르는 순간 바로 어두워짐(툭) -> 어두운 데서 다시 눌러야 티가 안 남
#     -> 한 단위 28초 (어두워진 뒤 다시 누름). 블럭 끝은 '끊는 곳'(빛이 다 바뀐 뒤 멈춰 있는 때)에서만 끝남
#   정지 색은 누르면 그 상태로 머묾 -> 한 단위 1초
EFFECTS = [
    # 버튼, 이름, 리모컨 버튼, 색, 설명, 클립 시간, 최소 반복
    ('fade', '페이드', 'FADE', '#a0703a',
     '누르면 바로 어두워짐 -> G 서서히 켜짐 -> G 만 -> B 서서히 켜져 양쪽 -> G 서서히 꺼짐 -> B 만 -> B 서서히 꺼져 어둠 (28초).\n'
     '반복하면 어둠에서 다시 누름. 블럭은 끊는 곳(G 다 켜짐 4.7 / 양쪽 14.7 / B 만 17.6 / 어둠 28초)에서만 끝남', 28.0, 1),
    ('smooth', '느린 교차', 'SMOOTH', '#86684a',
     'FADE 와 비슷하지만 어둠이 더 길고(4.4초) 양쪽 켜짐이 짧음, 30.2초마다 똑같이 되풀이.\n'
     '끊는 곳: G 다 켜짐 5.6 / 양쪽 15.5 / B 만 17.7 / 어둠 28초', 28.0, 1),
    ('both', '전체 켜기', 'W', '#c48a22', '두 묶음 다 켜짐', 1.0, 1),
    ('l2', 'G 묶음만', 'G · 노랑', '#3f8f60', 'G 묶음만 켜짐. 노랑 버튼도 똑같음 (11/26 카메라)', 1.0, 1),
    ('blue', 'B 묶음만', 'B · 남색 · 보라 · 자주 · 분홍', '#b59a4e',
     'B 묶음만 켜짐. 남색·보라·자주·분홍 버튼도 똑같음 (11/26 카메라)', 1.0, 1),
    ('l1', '전체 어둠', 'R', '#6b2a24', '아무것도 안 켜짐 = 어둠 (전원은 켜진 채라 다음 색 버튼이 바로 먹음, 11/26 카메라)', 1.0, 1),
    ('orange', 'G 은은히', '주황', '#c4692c', 'G 묶음 약하게 (G 의 약 4할, 11/26 카메라)', 1.0, 1),
    ('b2', 'G 희미하게', '빨강 줄 3째', '#c45a2e', 'G 묶음 더 약하게 (G 의 약 2할, 11/26 카메라)', 1.0, 1),
    ('b1', 'G 아주 희미', '빨강 줄 2째', '#a8402f', 'G 묶음 아주 약하게 (G 의 1할 안, 11/26 카메라)', 1.0, 1),
    ('off', '전원 끄기', '전원 끄기', '#3a3a3a', '전체 끔 (바로 꺼짐). 다음 블럭 앞에 켜기를 자동으로 넣음', 1.0, 1),
    ('on', '전원 켜기', '전원 켜기', '#4f6b4f', '꺼져 있을 때 켬 (꺼지기 전 상태로 돌아옴). 켜져 있으면 변화 없음', 1.0, 1),
    ('flash', '교차 점멸', 'FLASH', '#8a3a8a', '교차 점멸: 어둠 -> G -> B 를 0.2초씩, 0.6초마다 되풀이 (11/26 카메라).\n'
     '누르면 바로 어둠부터. 다음 블럭이 올 때까지 계속', 0.6, 1),
    ('strobe', '2초 단계 전환', 'STROBE', '#a03a5a', '2.1초마다 딱딱 바뀜: 어둠 -> G -> B -> G -> 양쪽(더 밝게) -> B -> 양쪽, 14.9초마다 되풀이 (11/26 카메라).\n'
     '누르면 바로 어둠부터. 끊는 곳은 단계마다', 14.93, 1),
    ('bright_up', '밝기 한 칸 위', '밝기 올림', '#6d6d6d', '한 단계 밝게. 반복 횟수만큼 클립 시간마다 누름 (누를 때마다 살짝 껌뻑, FADE 중엔 안 먹음)', 1.0, 1),
    ('bright_down', '밝기 한 칸 아래', '밝기 내림', '#555555', '한 단계 어둡게. 반복 횟수만큼 클립 시간마다 누름 (누를 때마다 살짝 껌뻑, 10번이면 꺼짐)', 1.0, 1),
]
REPEAT_PRESS = ('fade', 'smooth', 'bright_up', 'bright_down')     # 반복마다 다시 누르는 효과
SAME_AS = {'yellow': 'l2', 'a1': 'blue', 'a2': 'blue', 'a3': 'blue', 'a4': 'blue'}     # 똑같아서 합친 버튼
# 끊는 곳: 한 단위 안에서 블럭이 끝날 수 있는 때 (빛이 다 바뀌고 멈춰 있는 때), (초, 그때 모습)
CUTS = {
    'fade': [(4.7, 'G 다 켜짐'), (14.7, '양쪽 다 켜짐'), (17.6, 'B 만 남음'), (28.0, '어둠')],
    'smooth': [(5.6, 'G 다 켜짐'), (15.5, '양쪽 다 켜짐'), (17.7, 'B 만 남음'), (28.0, '어둠')],
    'flash': [(0.6, '한 바퀴')],
    'strobe': [(2.13, '어둠까지'), (4.27, 'G 까지'), (6.4, 'B 까지'), (8.53, 'G 까지'), (10.67, '양쪽(밝게)까지'),
               (12.8, 'B 까지'), (14.93, '양쪽까지')],
}
FX = {e[0]: e for e in EFFECTS}
# 프리셋 (12/1 사용자): 점멸기는 신호 하나를 받으면 다음 신호가 올 때까지 그 효과를 계속함
#   -> 프리셋 = 리모컨 버튼 한 번. 1 = 앰비언트, 2 = 하이라이트, 3 부터는 골라 쓰는 옵션
#   (버튼, 이름, 쓰임, 설명)
PRESETS = [
    ('fade', '페이드', '앰비언트', 'G 서서히 켜짐 -> 양쪽 -> B 만 -> 서서히 어둠, 약 30초마다 저절로 되풀이'),
    ('flash', '교차점멸', '하이라이트', '어둠 -> G -> B 를 0.2초씩 빠르게 번갈아 깜빡임'),
    ('smooth', '느린 교차', '옵션', '페이드와 비슷하지만 어둠이 더 길고 양쪽 켜짐이 짧음, 30초마다 되풀이'),
    ('strobe', '2초 단계 전환', '옵션', '2초마다 딱딱 바뀜: 어둠 -> G -> B -> G -> 양쪽 -> B -> 양쪽, 15초마다 되풀이'),
    ('both', '전체 켜기', '옵션', '두 묶음 다 켜진 채로 멈춤'),
    ('l2', 'G 묶음만', '옵션', '한 묶음(G)만 켜진 채로 멈춤'),
    ('blue', 'B 묶음만', '옵션', '다른 묶음(B)만 켜진 채로 멈춤'),
    ('orange', 'G 은은히', '옵션', 'G 묶음만 약하게(약 4할) 켜진 채로 멈춤'),
    ('b2', 'G 희미하게', '옵션', 'G 묶음만 더 약하게(약 2할)'),
    ('b1', 'G 아주 희미', '옵션', 'G 묶음만 아주 약하게(1할 안)'),
    ('l1', '전체 어둠', '옵션', '다 꺼진 것처럼 어둠 (전원은 켜진 채)'),
    ('off', '전원 끄기', '옵션', '전원 끔. 다른 프리셋을 누르면 켜고 그 효과로'),
]
PRESET_NUM = {p[0]: i + 1 for i, p in enumerate(PRESETS)}


def preset_label(k):
    i = PRESET_NUM[k] - 1
    return '%d. %s (%s)' % (i + 1, PRESETS[i][1], PRESETS[i][2])
# 하이라이트 영상은 앱 폴더 video\ 에 있을 때만 씀 (공개 저장소에는 영상 없음 -> 조명만)
HAS_VIDEO = os.path.exists(TL.video_path({'video': TL.VIDEO_FILE}))


# ---------------------------------------------------------------- 줄조명 예상 (미리보기)
# 효과마다 G·B 묶음 밝기 (0~1). 위 카메라 기록 시각 그대로. 밝기 한 칸·켜기는 앞 상태 유지로 봄
def _ramp(t, a, b, up):
    x = min(1.0, max(0.0, (t - a) / (b - a)))
    return x if up else 1.0 - x


_CROSS = {  # 어둠 끝, G 다 켜짐, B 켜지기 시작, 양쪽, G 꺼지기 시작, G 꺼짐 끝, B 꺼지기 시작, B 꺼짐 끝
    'fade': (3.5, 4.7, 13.6, 14.7, 16.6, 17.6, 26.4, 27.7),
    'smooth': (4.4, 5.6, 14.4, 15.5, 16.7, 17.7, 26.5, 27.9),
}
_STEADY = {'both': (1, 1), 'l2': (1, 0), 'blue': (0, 1), 'l1': (0, 0), 'orange': (0.4, 0), 'b2': (0.2, 0),
           'b1': (0.08, 0), 'off': (0, 0)}
_STROBE = [(0, 0), (1, 0), (0, 1), (1, 0), (1, 1), (0, 1), (1, 1)]


def fx_levels(k, t, prev):
    if k in _STEADY:
        return _STEADY[k]
    if k in _CROSS:
        d0, g1, b0, b1, gd0, gd1, bd0, bd1 = _CROSS[k]
        t %= 28.0
        g = 0.0 if t < d0 else _ramp(t, d0, g1, True) if t < g1 else 1.0 if t < gd0 else _ramp(t, gd0, gd1, False) if t < gd1 else 0.0
        b =0.0 if t < b0 else _ramp(t, b0, b1, True) if t < b1 else 1.0 if t < bd0 else _ramp(t, bd0, bd1, False) if t < bd1 else 0.0
        return g, b
    if k == 'flash':
        ph = t % 0.6
        return (0, 0) if ph < 0.2 else (1, 0) if ph < 0.4 else (0, 1)
    if k == 'strobe':
        return _STROBE[int((t % 14.93) / 2.133) % 7]
    return prev                     # on, bright_up, bright_down


def lane_levels(blocks, t):
    """그 줄의 t 초 때 G·B 밝기. 블럭이 끝나도 다음 블럭이 올 때까지 효과는 그대로 이어짐 (리모컨 성질)."""
    cur = (0.0, 0.0)
    for b in sorted(blocks, key=lambda b: b['start']):
        if b['start'] > t:
            break
        cur = fx_levels(b['fx'], t - b['start'], cur)
    return cur


class LampStrip(QtWidgets.QWidget):
    """영상 아래 줄조명 예상 모습. G·B 묶음 전구가 번갈아 달린 줄 두 가닥, 전구색."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.g = self.b = 0.0
        self.setMinimumHeight(130)
        self.setMaximumHeight(150)

    def set_gb(self, g, b):
        if abs(g - self.g) > 1e-3 or abs(b - self.b) > 1e-3:
            self.g, self.b = g, b
            self.update()

    def paintEvent(self, ev):
        import math
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing, True)
        W, H = self.width(), self.height()
        p.fillRect(self.rect(), QtGui.QColor('#0a0907'))
        n = max(14, int(W / 30))
        for row in range(2):
            y0 = H * (0.42 + 0.34 * row)
            pts = [(18 + i * (W - 36) / (n - 1), y0 + 8 * math.sin(i * 0.55 + row * 1.7)) for i in range(n)]
            p.setPen(QtGui.QPen(QtGui.QColor('#2e2a22'), 1.4))
            for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
                p.drawLine(QPointF(x1, y1), QPointF(x2, y2))
            for i, (x, y) in enumerate(pts):
                v = self.g if (i + row) % 2 == 0 else self.b
                if v > 0.02:
                    gr = QtGui.QRadialGradient(QPointF(x, y), 24)
                    gr.setColorAt(0, QtGui.QColor(255, 214, 140, int(230 * v)))
                    gr.setColorAt(0.45, QtGui.QColor(255, 190, 100, int(110 * v)))
                    gr.setColorAt(1, QtGui.QColor(255, 180, 90, 0))
                    p.setBrush(gr)
                    p.setPen(Qt.NoPen)
                    p.drawEllipse(QPointF(x, y), 24, 24)
                c = 0.15 + 0.85 * v
                p.setBrush(QtGui.QColor(int(70 + 185 * c), int(60 + 180 * c), int(45 + 155 * c)) if v > 0.02 else QtGui.QColor('#3a342a'))
                p.setPen(Qt.NoPen)
                p.drawEllipse(QPointF(x, y), 5.0, 5.0)
        p.setPen(QtGui.QColor('#8c8c8c'))
        p.drawText(QRectF(10, 4, W - 20, 18), Qt.AlignLeft | Qt.AlignVCenter,
                   '줄조명 예상   G 묶음 %d%%  ·  B 묶음 %d%%' % (self.g * 100, self.b * 100))
        p.end()


def fx_name(k):
    return FX[k][1] if k in FX else k


# ---------------------------------------------------------------- 저장 · 순서표로 바꾸기
def default_show():
    # 기본 (12/1 사용자): 1. 페이드 = 앰비언트, 2. 교차점멸 = 하이라이트 (30초 뒤 앰비언트로)
    return {'effects': {e[0]: {'unit': e[5], 'min_n': e[6]} for e in EFFECTS},
            'lanes': {'highlight': preset_lane('flash', 'highlight'),
                      'ambient': preset_lane('fade', 'ambient')},
            'back_to_ambient': True,
            # 폼포 태그 자동 재생: 태그 올림 -> 하이라이트 -> 끝나면 앰비언트 되풀이
            'tag': {'auto': False, 'url': 'ws://localhost:8767', 'min_rssi': None}}


HIGHLIGHT_SEC = 30.0


def preset_lane(k, lane):
    """프리셋 하나로 된 줄. 신호는 맨 앞에서 한 번만 감 (점멸기가 다음 신호까지 그 효과를 계속함).
    하이라이트는 약 30초 동안 블럭을 잡아 두고 끝나면 앰비언트로, 앰비언트는 한 번 보내고 그대로 둠."""
    e = FX[k]
    unit = e[5]
    if lane == 'highlight':
        n, end = fit_len(k, unit, 1, HIGHLIGHT_SEC)
    else:
        n, end = 1, (CUTS[k][-1][0] if k in CUTS else unit)
    return [{'fx': k, 'start': 0.0, 'unit': unit, 'n': n,
             'end': end, 'note': '%s: %s' % (preset_label(k), dict((p[0], p[3]) for p in PRESETS)[k])}]


def lane_preset(blocks):
    """줄이 프리셋 하나로만 돼 있으면 그 버튼, 아니면 None (직접 고친 줄)."""
    return blocks[0]['fx'] if len(blocks) == 1 and blocks[0]['fx'] in PRESET_NUM and blocks[0]['start'] == 0 else None


def load_show():
    show = default_show()
    if os.path.exists(SHOW_PATH):
        try:
            with open(SHOW_PATH, encoding='utf-8') as f:
                raw = json.load(f)
            for k, v in raw.get('effects', {}).items():
                if k in show['effects']:
                    show['effects'][k].update(v)
            for k in CUTS:                                  # 끊는 곳이 있는 효과는 단위를 실측값으로 고정
                show['effects'][k]['unit'] = default_show()['effects'][k]['unit']
            for k in show['lanes']:
                bl = raw.get('lanes', {}).get(k, [])
                for b in bl:
                    b['fx'] = SAME_AS.get(b.get('fx'), b.get('fx'))
                    if b.get('fx') in CUTS:
                        b['unit'] = show['effects'][b['fx']]['unit']
                        if all(abs(c - b.get('end', -1)) > 1e-6 for c, _ in CUTS[b['fx']]):
                            b['end'] = b['unit']
                    else:
                        b['end'] = b['unit']
                show['lanes'][k] = [b for b in bl if b.get('fx') in FX]
            show['back_to_ambient'] = bool(raw.get('back_to_ambient', True))
            rt = raw.get('tag') if isinstance(raw.get('tag'), dict) else {}
            show['tag'].update({k: rt[k] for k in show['tag'] if k in rt})
        except (OSError, ValueError):
            pass
    return show


def save_show(show):
    with open(SHOW_PATH, 'w', encoding='utf-8') as f:
        json.dump(show, f, ensure_ascii=False, indent=1)


def cuts(k, unit):
    return CUTS.get(k) or [(unit, '')]


def blen(b):
    """블럭 길이 = (반복 - 1) x 클립 시간 + 마지막 단위가 끝나는 곳."""
    return round((b['n'] - 1) * b['unit'] + b.get('end', b['unit']), 2)


def fit_len(k, unit, min_n, target, most=None):
    """target 에 가장 가까운 허용 길이 -> (반복, 끝나는 곳). most 가 있으면 그보다 길지 않게."""
    best = None
    for n in range(min_n, max(min_n, int(target / unit) + 3) + 1):
        for c, _ in cuts(k, unit):
            ln = (n - 1) * unit + c
            if most is not None and ln > most + 1e-6:
                continue
            if best is None or abs(ln - target) < abs(best[0] - target):
                best = (ln, n, c)
    if best is None:
        return min_n, cuts(k, unit)[0][0]
    return best[1], best[2]


def end_name(b):
    for c, name in CUTS.get(b['fx'], []):
        if abs(c - b.get('end', b['unit'])) < 1e-6:
            return name
    return ''


def ripple(show, lane, b):
    """b 와 겹치는 뒤 블럭들을 뒤로 밀어 겹치지 않게."""
    end = b['start'] + blen(b)
    for x in sorted(show['lanes'][lane], key=lambda x: x['start']):
        if x is b or x['start'] < b['start']:
            continue
        if x['start'] < end - 1e-6:
            x['start'] = round(end, 2)
        end = x['start'] + blen(x)


def compile_lane(blocks, lane):
    """블럭들 -> 재생기 순서표. 맨 앞과 '끔' 뒤 블럭 앞에는 켜기를 넣음 (꺼져 있으면 켜기 말고는 안 먹음)."""
    steps, need_on = [], True
    end = 0.0
    for b in sorted(blocks, key=lambda b: b['start']):
        t, k = b['start'], b['fx']
        end = max(end, t + blen(b))
        if k == 'off':
            steps.append([round(t, 2), 'off', '끔', 1, 0.0])
            need_on = True
            continue
        if k == 'on':
            need_on = False
        elif need_on:
            on_t = max(0.0, t - 0.3)
            steps.append([round(on_t, 2), 'on', '켜기', 1, 0.0])
            t = max(t, on_t + 0.3)
            need_on = False
        if k in REPEAT_PRESS:
            for i in range(b['n']):
                steps.append([round(max(t, b['start'] + i * b['unit']), 2), k, '%s %d/%d' % (fx_name(k), i + 1, b['n']), 1, 0.0])
        else:
            steps.append([round(t, 2), k, fx_name(k), 1, 0.0])
    # 앰비언트도 한 번만 보냄: 점멸기가 다음 신호까지 그 효과를 계속 되풀이함 (12/1 사용자)
    tl = {'steps': steps, 'loop': False}
    if lane == 'highlight' and HAS_VIDEO:
        tl.update(length=round(max(TL.VIDEO_LEN, end), 2), video=TL.VIDEO_FILE, video_at=0.0, now=True)
    elif lane == 'highlight':
        tl.update(length=round(max(1.0, end), 2), now=True)
    else:                                   # 앰비언트: 마지막 신호를 보내면 끝 (조명은 그대로 계속)
        tl['length'] = round(max([1.0] + [s[0] + 0.5 for s in steps]), 2)
    return tl


# ---------------------------------------------------------------- 효과 블럭 (팔레트)
class Tile(QtWidgets.QWidget):
    """영상 아래 효과 블럭 하나. 누르면 고르기, 끌면 타임라인에 놓기."""
    picked = QtCore.Signal(str)
    fire = QtCore.Signal(str)               # 두 번 누르기: 줄조명에 바로 보내 보기

    def __init__(self, key, show, parent=None):
        super().__init__(parent)
        self.key, self.show = key, show
        self.on = False
        self._press = None
        self.setFixedSize(108, 46)
        self.setCursor(Qt.OpenHandCursor)
        self.setToolTip('%s\n\n누르기: 오른쪽에서 클립 시간·반복 정하기\n두 번 누르기: 멈춰 있을 때 줄조명에 바로 보내 보기\n끌기: 타임라인에 놓기' % FX[key][4])

    def paintEvent(self, e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        col = QtGui.QColor(FX[self.key][3])
        path = QtGui.QPainterPath()
        path.addRoundedRect(r, 5, 5)
        p.fillPath(path, col)
        p.setPen(QtGui.QPen(QtGui.QColor('#ffffff') if self.on else col.darker(160), 2 if self.on else 1))
        p.drawPath(path)
        f = p.font()
        f.setBold(True)
        f.setPointSizeF(9)
        p.setFont(f)
        p.setPen(QtGui.QColor('white'))
        p.drawText(r.adjusted(7, 3, -4, -22), Qt.AlignLeft | Qt.AlignVCenter, p.fontMetrics().elidedText(FX[self.key][1], Qt.ElideRight, int(r.width() - 11)))
        f.setBold(False)
        f.setPointSizeF(7.5)
        p.setFont(f)
        p.setPen(QtGui.QColor(255, 255, 255, 190))
        ef = self.show['effects'][self.key]
        sub = '%s · %s' % (FX[self.key][2].split(' ')[0], ('%g초~' % CUTS[self.key][0][0]) if self.key in CUTS else '%g초' % (ef['unit'] * ef['min_n']))
        p.drawText(r.adjusted(7, 22, -4, -3), Qt.AlignLeft | Qt.AlignVCenter, sub)
        p.end()

    def mousePressEvent(self, e):
        self._press = e.position()
        self.picked.emit(self.key)

    def mouseMoveEvent(self, e):
        if self._press is not None and (e.position() - self._press).manhattanLength() > 6:
            self._press = None
            drag = QtGui.QDrag(self)
            mime = QtCore.QMimeData()
            mime.setData(MIME, self.key.encode())
            drag.setMimeData(mime)
            pm = self.grab()
            drag.setPixmap(pm)
            drag.setHotSpot(QtCore.QPoint(10, pm.height() // 2))
            drag.exec(Qt.CopyAction)

    def mouseReleaseEvent(self, e):
        self._press = None

    def mouseDoubleClickEvent(self, e):
        self._press = None
        if e.button() == Qt.LeftButton:
            self.fire.emit(self.key)


# ---------------------------------------------------------------- 타임라인 (두 줄)
HEAD_W = 132
RULER_H = 28
LANE_H = 58
EDGE = 7


class Timeline(QtWidgets.QWidget):
    changed = QtCore.Signal()
    willChange = QtCore.Signal()
    selected = QtCore.Signal(object)        # (줄, 블럭) 또는 None
    fire = QtCore.Signal(str)               # 블럭 두 번 누르기: 그 효과를 줄조명에 바로 보내 보기
    seek = QtCore.Signal(float)
    viewChanged = QtCore.Signal()

    def __init__(self, show, parent=None):
        super().__init__(parent)
        self.show = show
        self.sel = None                     # (줄, 블럭 dict)
        self.drag = None
        self.ghost = None                   # 끌어 놓기 중 (줄, 시작, 길이, 효과)
        self.playhead = 0.0
        self.play_lane = None
        self.pps = None
        self.sx = 0.0
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        h = RULER_H + LANE_H * len(LANES) + 2
        self.setMinimumHeight(h)
        self.setMaximumHeight(h)

    # 자리
    def total(self):
        ends = [b['start'] + blen(b) for k, _ in LANES for b in self.show['lanes'][k]]
        return max([(TL.VIDEO_LEN + 5) if HAS_VIDEO else 40.0] + [e + 10 for e in ends])

    def fit_pps(self):
        return (self.width() - HEAD_W - 20) / self.total()

    def scale(self):
        return self.pps or self.fit_pps()

    def t2x(self, t):
        return HEAD_W + 8 + t * self.scale() - self.sx

    def x2t(self, x):
        return (x - HEAD_W - 8 + self.sx) / self.scale()

    def content_w(self):
        return self.total() * self.scale() + HEAD_W + 20

    def set_zoom(self, pps):
        c = self.x2t(HEAD_W + (self.width() - HEAD_W) / 2)
        self.pps = None if (pps is None or pps <= self.fit_pps() * 1.001) else pps
        self.sx = 0.0 if self.pps is None else max(0.0, c * self.pps - (self.width() - HEAD_W) / 2)
        self.clamp()

    def clamp(self):
        self.sx = max(0.0, min(self.sx, max(0.0, self.content_w() - self.width())))
        self.viewChanged.emit()
        self.update()

    def lane_at(self, y):
        i = int((y - RULER_H) // LANE_H)
        return LANES[i][0] if 0 <= i < len(LANES) and y >= RULER_H else None

    def lane_y(self, lane):
        return RULER_H + [k for k, _ in LANES].index(lane) * LANE_H

    def brect(self, lane, b):
        y = self.lane_y(lane)
        return QRectF(self.t2x(b['start']), y + 6, max(6.0, blen(b) * self.scale()), LANE_H - 12)

    def blocks(self, lane):
        return sorted(self.show['lanes'][lane], key=lambda b: b['start'])

    def hit(self, pos):
        lane = self.lane_at(pos.y())
        if lane is None or pos.x() < HEAD_W:
            return None, None, None
        for b in self.blocks(lane):
            r = self.brect(lane, b)
            if r.left() - 3 <= pos.x() <= r.right() + 3 and r.top() <= pos.y() <= r.bottom():
                if pos.x() >= r.right() - EDGE:
                    return lane, b, 'r'
                if pos.x() <= r.left() + EDGE and r.width() > 3 * EDGE:
                    return lane, b, 'l'
                return lane, b, 'move'
        return lane, None, None

    def neighbors(self, lane, b):
        bl = [x for x in self.blocks(lane) if x is not b]
        prev = max([x['start'] + blen(x) for x in bl if x['start'] <= b['start']] or [0.0])
        nxt = min([x['start'] for x in bl if x['start'] > b['start']] or [1e9])
        return prev, nxt

    def snap(self, lane, t, skip=None):
        """시작 시각: 0.1초 칸 + 옆 블럭 끝·재생 위치에 붙음 (8픽셀 안)."""
        t = max(0.0, round(t * 10) / 10.0)
        cands = [0.0, self.playhead] + [x['start'] + blen(x) for x in self.show['lanes'][lane] if x is not skip]
        best = min(cands, key=lambda c: abs(c - t))
        if abs(best - t) * self.scale() <= 8:
            t = best
        return round(t, 2)

    def ripple(self, lane, b):
        ripple(self.show, lane, b)

    # 그리기
    def paintEvent(self, e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing, True)
        W, H = self.width(), self.height()
        p.fillRect(self.rect(), QtGui.QColor('#1b1b1b'))
        sc = self.scale()
        f = p.font()
        f.setPointSizeF(8.5)
        p.setFont(f)
        step = next((s for s in (0.5, 1, 2, 5, 10, 15, 30, 60) if s * sc >= 60), 120)
        # 줄 바탕
        for i, (k, name) in enumerate(LANES):
            y = RULER_H + i * LANE_H
            p.fillRect(QRectF(HEAD_W, y, W - HEAD_W, LANE_H), QtGui.QColor('#202020' if i % 2 == 0 else '#1d1d1d'))
            p.fillRect(QRectF(0, y + LANE_H - 1, W, 1), QtGui.QColor('#101010'))
        p.setClipRect(QRectF(HEAD_W, 0, W - HEAD_W, H))
        # 하이라이트 줄의 영상 구간
        if HAS_VIDEO:
            y = self.lane_y('highlight')
            p.fillRect(QRectF(self.t2x(0), y, TL.VIDEO_LEN * sc, LANE_H - 1), QtGui.QColor(220, 170, 90, 22))
        # 눈금
        p.fillRect(QRectF(HEAD_W, 0, W - HEAD_W, RULER_H), QtGui.QColor('#262626'))
        t, T = 0.0, self.total()
        while t <= T:
            x = round(self.t2x(t)) + 0.5
            p.setPen(QtGui.QColor(255, 255, 255, 16))
            p.drawLine(QPointF(x, RULER_H), QPointF(x, H))
            p.setPen(QtGui.QColor('#666'))
            p.drawLine(QPointF(x, RULER_H - 9), QPointF(x, RULER_H))
            for k in range(1, 5):
                xm = x + step * sc * k / 5
                p.drawLine(QPointF(xm, RULER_H - 4), QPointF(xm, RULER_H))
            p.setPen(QtGui.QColor('#a0a0a0'))
            p.drawText(QPointF(x + 4, 16), '%g초' % t if t else '0')
            t = round(t + step, 6)
        p.fillRect(QRectF(HEAD_W, RULER_H - 1, W - HEAD_W, 1), QtGui.QColor('#0e0e0e'))
        # 블럭
        for lane, _ in LANES:
            for b in self.blocks(lane):
                self._block(p, lane, b)
        if self.ghost:
            lane, t0, ln, k = self.ghost
            r = QRectF(self.t2x(t0), self.lane_y(lane) + 6, ln * sc, LANE_H - 12)
            c = QtGui.QColor(FX[k][3])
            c.setAlpha(120)
            p.setPen(QtGui.QPen(QtGui.QColor('white'), 1.5, Qt.DashLine))
            p.setBrush(c)
            p.drawRoundedRect(r, 5, 5)
            p.setBrush(Qt.NoBrush)
        # 재생 위치
        x = round(self.t2x(self.playhead)) + 0.5
        p.setPen(QtGui.QPen(QtGui.QColor('#f0b040'), 1.6))
        p.drawLine(QPointF(x, 10), QPointF(x, H))
        p.setBrush(QtGui.QColor('#f0b040'))
        p.setPen(Qt.NoPen)
        p.drawPolygon([QPointF(x - 6, 0), QPointF(x + 6, 0), QPointF(x + 6, 8), QPointF(x, 14), QPointF(x - 6, 8)])
        p.setBrush(Qt.NoBrush)
        p.setClipping(False)
        # 줄 이름
        p.fillRect(QRectF(0, 0, HEAD_W, H), QtGui.QColor('#232323'))
        for i, (k, name) in enumerate(LANES):
            y = RULER_H + i * LANE_H
            if self.play_lane == k:
                p.fillRect(QRectF(0, y, 4, LANE_H - 1), QtGui.QColor('#35c46a'))
            p.setPen(QtGui.QColor('#e0e0e0'))
            fb = p.font()
            fb.setBold(True)
            p.setFont(fb)
            p.drawText(QRectF(14, y, HEAD_W - 18, LANE_H / 2 + 4), Qt.AlignLeft | Qt.AlignBottom, name.split(' (')[0])
            fb.setBold(False)
            p.setFont(fb)
            p.setPen(QtGui.QColor('#8c8c8c'))
            sub = ('영상과 함께' if HAS_VIDEO else '끝나면 앰비언트로') if k == 'highlight' else '보내고 그대로'
            p.drawText(QRectF(14, y + LANE_H / 2 + 2, HEAD_W - 18, LANE_H / 2 - 4), Qt.AlignLeft | Qt.AlignTop, sub)
        p.fillRect(QRectF(HEAD_W - 1, 0, 1, H), QtGui.QColor('#0c0c0c'))
        p.end()

    def _block(self, p, lane, b):
        r = self.brect(lane, b)
        sel = self.sel is not None and self.sel[1] is b
        col = QtGui.QColor(FX[b['fx']][3])
        path = QtGui.QPainterPath()
        path.addRoundedRect(r, 5, 5)
        p.fillPath(path, col.lighter(115) if sel else col)
        # 반복 칸 나눔 (클립 시간 단위)
        if b['n'] > 1:
            p.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0, 90), 1, Qt.DashLine))
            for i in range(1, b['n']):
                x = r.left() + i * b['unit'] * self.scale()
                p.drawLine(QPointF(x, r.top() + 4), QPointF(x, r.bottom() - 4))
        p.setPen(QtGui.QPen(QtGui.QColor('white') if sel else col.darker(170), 2 if sel else 1))
        p.drawPath(path)
        if sel:                             # 늘리기 손잡이
            p.setBrush(QtGui.QColor('white'))
            p.setPen(Qt.NoPen)
            for x in (r.left() + 2, r.right() - 5):
                p.drawRoundedRect(QRectF(x, r.top() + r.height() / 2 - 9, 3, 18), 1.5, 1.5)
            p.setBrush(Qt.NoBrush)
        if r.width() > 30:
            p.setPen(QtGui.QColor('white'))
            fb = p.font()
            fb.setBold(True)
            p.setFont(fb)
            p.drawText(r.adjusted(9, 4, -6, -r.height() / 2), Qt.AlignLeft | Qt.AlignVCenter,
                       p.fontMetrics().elidedText(FX[b['fx']][1], Qt.ElideRight, int(r.width() - 15)))
            fb.setBold(False)
            p.setFont(fb)
            p.setPen(QtGui.QColor(255, 255, 255, 185))
            info = '%g초' % blen(b) + (' (%d번)' % b['n'] if b['n'] > 1 else '') + ('  · 끝: %s' % end_name(b) if b['fx'] in CUTS else '')
            p.drawText(r.adjusted(9, r.height() / 2, -6, -4), Qt.AlignLeft | Qt.AlignVCenter,
                       p.fontMetrics().elidedText(info, Qt.ElideRight, int(r.width() - 15)))

    # 마우스
    def mousePressEvent(self, e):
        self.setFocus()
        pos = e.position()
        if e.button() != Qt.LeftButton:
            return
        lane, b, part = self.hit(pos)
        if b is None:
            if pos.x() >= HEAD_W:
                self.drag = 'seek'
                self._seek(pos.x())
            self.select(None)
            return
        self.select((lane, b))
        self.drag = {'lane': lane, 'b': b, 'part': part, 'x0': pos.x(), 'start': b['start'], 'len': blen(b), 'moved': False}

    def mouseDoubleClickEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        lane, b, part = self.hit(e.position())
        if b is None:
            self.mousePressEvent(e)
            return
        self.drag = None
        self.select((lane, b))
        self.fire.emit(b['fx'])

    def select(self, s):
        self.sel = s
        self.selected.emit(s)
        self.update()

    def _seek(self, x):
        self.playhead = max(0.0, self.x2t(x))
        self.seek.emit(self.playhead)
        self.update()

    def mouseMoveEvent(self, e):
        pos = e.position()
        if self.drag == 'seek':
            self._seek(pos.x())
            return
        if isinstance(self.drag, dict):
            d = self.drag
            if not d['moved']:
                if abs(pos.x() - d['x0']) < 3:
                    return
                self.willChange.emit()
                d['moved'] = True
            b, lane = d['b'], d['lane']
            dt = (pos.x() - d['x0']) / self.scale()
            minn = self.show['effects'][b['fx']]['min_n']
            if d['part'] == 'r':            # 오른쪽 끝: 허용 길이(클립 시간 단위 + 끊는 곳)로만
                b['n'], b['end'] = fit_len(b['fx'], b['unit'], minn, d['len'] + dt)
                self.ripple(lane, b)
            elif d['part'] == 'l':          # 왼쪽 끝: 끝은 그대로
                end_t = d['start'] + d['len']
                prev, _ = self.neighbors(lane, b)
                b['n'], b['end'] = fit_len(b['fx'], b['unit'], minn, d['len'] - dt, most=end_t - prev)
                b['start'] = round(max(0.0, end_t - blen(b)), 2)
            else:                           # 옮기기: 옆 블럭과 안 겹치게
                prev, nxt = self.neighbors(lane, b)
                t = self.snap(lane, d['start'] + dt, skip=b)
                b['start'] = round(min(max(t, prev), max(prev, nxt - blen(b))), 2)
            QtWidgets.QToolTip.showText(e.globalPosition().toPoint(), '%g초부터 %g초 (%d번)' % (b['start'], blen(b), b['n']), self)
            self.selected.emit(self.sel)
            self.viewChanged.emit()
            self.update()
            return
        lane, b, part = self.hit(pos)
        self.setCursor(Qt.SizeHorCursor if part in ('l', 'r') else Qt.OpenHandCursor if b else Qt.ArrowCursor)
        if b is not None and b.get('note'):
            QtWidgets.QToolTip.showText(e.globalPosition().toPoint(), '%s  %g~%g초\n%s' % (FX[b['fx']][1], b['start'], b['start'] + blen(b), b['note']), self)

    def mouseReleaseEvent(self, e):
        if isinstance(self.drag, dict) and self.drag['moved']:
            self.changed.emit()
        self.drag = None

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Delete, Qt.Key_Backspace) and self.sel:
            self.delete_sel()
        else:
            super().keyPressEvent(e)

    def delete_sel(self):
        if self.sel:
            self.willChange.emit()
            lane, b = self.sel
            self.show['lanes'][lane].remove(b)
            self.select(None)
            self.changed.emit()

    def wheelEvent(self, e):
        d = e.angleDelta().y() or e.angleDelta().x()
        if e.modifiers() & Qt.ControlModifier:
            self.set_zoom(self.scale() * (1.2 if d > 0 else 1 / 1.2))
        elif self.pps:
            self.sx -= d
            self.clamp()

    # 끌어 놓기
    def _drop_place(self, e):
        lane = self.lane_at(e.position().y())
        k = bytes(e.mimeData().data(MIME)).decode()
        if lane is None or k not in FX:
            return None
        ef = self.show['effects'][k]
        return lane, self.snap(lane, self.x2t(e.position().x())), ef['unit'] * ef['min_n'], k

    def dragEnterEvent(self, e):
        if e.mimeData().hasFormat(MIME):
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        self.ghost = self._drop_place(e) if e.mimeData().hasFormat(MIME) else None
        if self.ghost:
            e.acceptProposedAction()
        else:
            e.ignore()
        self.update()

    def dragLeaveEvent(self, e):
        self.ghost = None
        self.update()

    def dropEvent(self, e):
        g = self._drop_place(e)
        self.ghost = None
        if not g:
            return
        lane, t, ln, k = g
        self.place(lane, t, k)
        e.acceptProposedAction()

    def place(self, lane, t, k):
        """효과 블럭을 줄에 놓음 (기본 클립 시간 x 최소 반복). 다른 블럭 한가운데면 그 블럭 끝으로, 뒤 블럭은 밀림."""
        self.willChange.emit()
        ef = self.show['effects'][k]
        for x in self.blocks(lane):
            if x['start'] < t < x['start'] + blen(x) - 1e-6:
                t = round(x['start'] + blen(x), 2)
        b = {'fx': k, 'start': round(t, 2), 'unit': ef['unit'], 'n': ef['min_n'], 'end': ef['unit']}
        self.show['lanes'][lane].append(b)
        self.ripple(lane, b)
        self.select((lane, b))
        self.changed.emit()
        return b


# ---------------------------------------------------------------- 오른쪽 효과 조절
class Inspector(QtWidgets.QWidget):
    changed = QtCore.Signal()
    willChange = QtCore.Signal()
    effectChanged = QtCore.Signal()

    def __init__(self, show, parent=None):
        super().__init__(parent)
        self.show = show
        self.mode = None                    # ('fx', 효과) 또는 ('block', 줄, 블럭)
        self.loading = False
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)
        self.title = QtWidgets.QLabel()
        self.title.setObjectName('title')
        self.sub = QtWidgets.QLabel()
        self.sub.setObjectName('dim')
        lay.addWidget(self.title)
        lay.addWidget(self.sub)
        self.swatch = QtWidgets.QFrame()
        self.swatch.setFixedHeight(5)
        lay.addWidget(self.swatch)
        form = QtWidgets.QFormLayout()
        form.setLabelAlignment(Qt.AlignLeft)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(8)

        def spin(lo, hi, dec, suffix, step):
            s = QtWidgets.QDoubleSpinBox() if dec else QtWidgets.QSpinBox()
            s.setRange(lo, hi)
            if dec:
                s.setDecimals(dec)
            s.setSingleStep(step)
            s.setSuffix(suffix)
            s.setKeyboardTracking(False)
            return s
        self.unit = spin(0.3, 120, 1, ' 초', 0.5)
        self.min_n = spin(1, 50, 0, ' 번', 1)
        self.start = spin(0, 3600, 1, ' 초', 0.1)
        self.n = spin(1, 200, 0, ' 번', 1)
        self.length = QtWidgets.QLabel()
        self.endbox = QtWidgets.QComboBox()
        self.l_end = QtWidgets.QLabel('끝나는 곳')
        self.l_unit = QtWidgets.QLabel('클립 시간')
        self.l_min = QtWidgets.QLabel('최소 반복')
        self.l_start = QtWidgets.QLabel('시작')
        self.l_n = QtWidgets.QLabel('반복')
        self.l_len = QtWidgets.QLabel('길이')
        form.addRow(self.l_start, self.start)
        form.addRow(self.l_unit, self.unit)
        form.addRow(self.l_n, self.n)
        form.addRow(self.l_end, self.endbox)
        form.addRow(self.l_min, self.min_n)
        form.addRow(self.l_len, self.length)
        lay.addLayout(form)
        self.desc = QtWidgets.QLabel()
        self.desc.setWordWrap(True)
        self.desc.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        g = QtWidgets.QLabel('하는 일')
        g.setObjectName('group')
        lay.addWidget(g)
        lay.addWidget(self.desc)
        lay.addStretch(1)
        self.del_btn = QtWidgets.QPushButton('이 블럭 지우기  (Delete)')
        lay.addWidget(self.del_btn)
        self.unit.valueChanged.connect(self._unit)
        self.min_n.valueChanged.connect(self._min_n)
        self.start.valueChanged.connect(self._start)
        self.n.valueChanged.connect(self._n)
        self.endbox.currentIndexChanged.connect(self._end)
        self.set_fx('fade')

    def _rows(self, block, k):
        for w in (self.l_start, self.start, self.l_n, self.n, self.l_len, self.length, self.del_btn):
            w.setVisible(block)
        for w in (self.l_end, self.endbox):
            w.setVisible(block and k in CUTS)
        for w in (self.l_min, self.min_n):
            w.setVisible(not block)
        self.unit.setEnabled(not block and k not in CUTS)      # FADE·SMOOTH 단위는 실측값 고정

    def set_fx(self, k):
        self.mode = ('fx', k)
        e, ef = FX[k], self.show['effects'][k]
        self.loading = True
        self._rows(False, k)
        self.title.setText(e[1])
        self.sub.setText('리모컨 %s  ·  효과 블럭 기본값 (끌어 놓을 때·늘릴 때 이 단위로)' % e[2])
        self.swatch.setStyleSheet('background:%s;border:0;' % e[3])
        self.unit.setValue(ef['unit'])
        self.min_n.setValue(ef['min_n'])
        tail = ('\n\n블럭 끝을 잡고 늘리면 끊는 곳(%s)과 %g초 단위로만 늘고 줄어듦.' % (', '.join('%g초 %s' % c for c in CUTS[k]), ef['unit'])
                if k in CUTS else '\n\n블럭 길이 = 클립 시간 x 반복. 블럭 끝을 잡고 늘리면 클립 시간씩 늘어남.')
        self.desc.setText(e[4] + tail)
        self.loading = False

    def set_block(self, sel):
        if sel is None:
            if self.mode and self.mode[0] == 'block':
                self.set_fx(self.mode[2]['fx'])
            return
        lane, b = sel
        self.mode = ('block', lane, b)
        e = FX[b['fx']]
        self.loading = True
        self._rows(True, b['fx'])
        self.title.setText(e[1])
        self.sub.setText('%s 타임라인 블럭  ·  리모컨 %s' % (dict(LANES)[lane].split(' (')[0], e[2]))
        self.swatch.setStyleSheet('background:%s;border:0;' % e[3])
        self.start.setValue(b['start'])
        self.unit.setValue(b['unit'])
        self.n.setMinimum(self.show['effects'][b['fx']]['min_n'])
        self.n.setValue(b['n'])
        self.endbox.clear()
        for c, name in cuts(b['fx'], b['unit']):
            self.endbox.addItem('%g초  %s' % (c, name), c)
        self.endbox.setCurrentIndex(max(0, self.endbox.findData(b.get('end', b['unit']))))
        self.length.setText('%g 초  (%g ~ %g초)' % (blen(b), b['start'], b['start'] + blen(b)))
        self.desc.setText(('왜 여기서: %s\n\n' % b['note'] if b.get('note') else '') + e[4])
        self.loading = False

    def _unit(self, v):
        if self.loading or self.mode[0] != 'fx':
            return
        self.show['effects'][self.mode[1]]['unit'] = round(v, 2)
        self.effectChanged.emit()

    def _min_n(self, v):
        if self.loading or self.mode[0] != 'fx':
            return
        self.show['effects'][self.mode[1]]['min_n'] = int(v)
        self.effectChanged.emit()

    def _start(self, v):
        if self.loading or self.mode[0] != 'block':
            return
        self.willChange.emit()
        lane, b = self.mode[1], self.mode[2]
        others = [x for x in self.show['lanes'][lane] if x is not b]
        prev = max([x['start'] + blen(x) for x in others if x['start'] <= v] or [0.0])
        b['start'] = round(max(v, prev), 2)
        ripple(self.show, lane, b)
        self.set_block((lane, b))
        self.changed.emit()

    def _end(self, i):
        if self.loading or not self.mode or self.mode[0] != 'block' or i < 0:
            return
        self.willChange.emit()
        lane, b = self.mode[1], self.mode[2]
        b['end'] = self.endbox.itemData(i)
        ripple(self.show, lane, b)
        self.set_block((lane, b))
        self.changed.emit()

    def _n(self, v):
        if self.loading or self.mode[0] != 'block':
            return
        self.willChange.emit()
        lane, b = self.mode[1], self.mode[2]
        b['n'] = int(v)
        ripple(self.show, lane, b)
        self.set_block((lane, b))
        self.changed.emit()


# ---------------------------------------------------------------- 창
class Editor(QtWidgets.QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('줄조명 연출 편집')
        self.show_data = load_show()
        self.history, self.future = [], []
        # 보드·리모컨 배우기는 예전 창의 것을 그대로 씀 (창은 '리모컨 설정' 을 누를 때만 보임)
        self.remote = A.Window()
        self.remote.hide()
        self.remote.center.removeTab(0)
        self.rdlg = QtWidgets.QDialog(self)
        self.rdlg.setWindowTitle('리모컨 설정 (보드 연결 · 신호 배우기 · 보내기 · 기록)')
        self.rdlg.resize(980, 700)
        dl = QtWidgets.QVBoxLayout(self.rdlg)
        pr = QtWidgets.QHBoxLayout()
        pr.addWidget(QtWidgets.QLabel('보드 포트'))
        for w in (self.remote.port_box, self.remote.refresh_btn, self.remote.connect_btn):
            pr.addWidget(w)
        pr.addWidget(self.remote.status, 1)
        dl.addLayout(pr)
        # 폼포 태그 자동 재생 설정 (푸빌라 손 브리지 주소, 약한 태그 거르기)
        tr = QtWidgets.QHBoxLayout()
        tr.addWidget(QtWidgets.QLabel('폼포 태그 브리지 주소'))
        self.tag_url = QtWidgets.QLineEdit(self.show_data['tag']['url'])
        self.tag_url.setToolTip('푸빌라 손 브리지(hand_bridge.py). 같은 PC 면 ws://localhost:8767, 다른 PC 면 ws://그 PC 주소:8767')
        self.tag_url.editingFinished.connect(self.tag_settings)
        tr.addWidget(self.tag_url, 1)
        tr.addWidget(QtWidgets.QLabel('이보다 약한 태그는 무시 (rssi)'))
        self.tag_rssi = QtWidgets.QSpinBox()
        self.tag_rssi.setRange(-100, 0)
        self.tag_rssi.setSpecialValueText('안 거름')
        mr = self.show_data['tag']['min_rssi']
        self.tag_rssi.setValue(-100 if mr is None else int(mr))
        self.tag_rssi.setToolTip('0 에 가까울수록 가까운 태그. 손 위 약 -27, 50cm 약 -38~-49 (11/17 실측). 맨 아래 = 안 거름')
        self.tag_rssi.valueChanged.connect(self.tag_settings)
        tr.addWidget(self.tag_rssi)
        dl.addLayout(tr)
        dl.addWidget(self.remote.center, 1)
        self.bridge = self.remote.bridge
        self.bridge.state.connect(lambda ok, t: self.refresh())
        self.bridge.checked.connect(lambda ok: self.refresh())
        self.bridge.checked.connect(lambda ok: self.auto_ambient() if ok else None)
        self.bridge.acked.connect(self.on_acked)
        self.ack_text = ''
        self.tags = TAG.TagListener(self)
        self.tags.tagOn.connect(self.on_tag)
        self.tags.linkChanged.connect(lambda ok, t: self.show_tag_state(t))
        self.tag_text = '꺼짐'
        self.player = TL.TimelinePlayer(lambda k: self.remote.send_action(k, quiet=True), time.monotonic)
        self.video = A.VideoView(self) if (A.QtMultimedia and HAS_VIDEO) else None
        self.video_started = False
        self.pv = None

        # 위 줄
        top = QtWidgets.QWidget()
        top.setObjectName('panel')
        tb = QtWidgets.QHBoxLayout(top)
        tb.setContentsMargins(10, 6, 10, 6)
        tb.setSpacing(8)
        self.hl_btn = QtWidgets.QPushButton('▶  하이라이트 내보내기')
        self.hl_btn.setObjectName('go')
        self.amb_btn = QtWidgets.QPushButton('앰비언트 내보내기')
        self.amb_btn.setObjectName('big')
        self.stop_btn = QtWidgets.QPushButton('■  멈춤')
        self.stop_btn.setObjectName('big')
        self.hl_btn.clicked.connect(lambda: self.run('highlight'))
        self.amb_btn.clicked.connect(lambda: self.run('ambient'))
        self.stop_btn.clicked.connect(self.stop)
        for b in (self.hl_btn, self.amb_btn, self.stop_btn):
            tb.addWidget(b)
        self.back_box = QtWidgets.QCheckBox('하이라이트 끝나면 앰비언트로')
        self.back_box.setChecked(self.show_data.get('back_to_ambient', True))
        self.back_box.toggled.connect(lambda on: (self.show_data.update(back_to_ambient=on), save_show(self.show_data)))
        tb.addSpacing(6)
        tb.addWidget(self.back_box)
        tb.addSpacing(12)
        self.auto_box = QtWidgets.QCheckBox('폼포 태그 자동')
        self.auto_box.setToolTip('켜 두면: 평소 앰비언트, 폼포 태그가 올라오면 하이라이트, 끝나면 다시 앰비언트.\n'
                                 '하이라이트 도는 중에 올라온 태그는 무시. 브리지 주소는 "리모컨 설정" 창 위쪽')
        self.auto_box.setChecked(bool(self.show_data['tag']['auto']))
        self.auto_box.toggled.connect(self.set_auto)
        tb.addWidget(self.auto_box)
        self.tag_lab = QtWidgets.QLabel()
        self.tag_lab.setObjectName('dim')
        tb.addWidget(self.tag_lab)
        tb.addSpacing(12)
        self.now_lab = QtWidgets.QLabel('멈춰 있음')
        self.now_lab.setObjectName('dim')
        self.board_lab = QtWidgets.QLabel()
        self.board_lab.setObjectName('dim')
        self.board_lab.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        for lab in (self.now_lab, self.board_lab):      # 글이 길어도 창이 노트북 화면보다 넓어지지 않게
            lab.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        tb.addWidget(self.now_lab, 3)
        tb.addWidget(self.board_lab, 2)
        rb = QtWidgets.QPushButton('리모컨 설정')
        rb.setToolTip('보드 포트 연결, 리모컨 신호 배우기·보내기, 기록')
        rb.clicked.connect(lambda: (self.rdlg.show(), self.rdlg.raise_()))
        tb.addWidget(rb)

        # 프리셋 줄: 번호 단추 = 그 효과를 한 번 보냄 (다음 신호까지 그대로), 오른쪽 = 앰비언트·하이라이트로 쓸 것 고르기
        pre = QtWidgets.QWidget()
        pre.setObjectName('panel')
        pb = QtWidgets.QGridLayout(pre)
        pb.setContentsMargins(10, 4, 10, 6)
        pb.setHorizontalSpacing(5)
        pb.setVerticalSpacing(4)
        plab = QtWidgets.QLabel('프리셋\n(한 번 보내면 그대로)')
        plab.setObjectName('dim')
        plab.setToolTip('누르면 그 효과를 줄조명에 한 번 보냄. 점멸기는 다음 신호가 올 때까지 그 효과를 계속함')
        pb.addWidget(plab, 0, 0, 2, 1)
        self.preset_btns = {}
        per = (len(PRESETS) + 1) // 2
        for i, (k, name, role, desc) in enumerate(PRESETS):
            b = QtWidgets.QPushButton('%d. %s' % (i + 1, name) + ('' if role == '옵션' else ' (%s)' % role))
            b.setToolTip('%s\n%s\n\n누르면 한 번 보냄 (다음 신호까지 그대로)' % (preset_label(k), desc))
            b.setMinimumWidth(92)
            b.clicked.connect(lambda _=False, k=k: self.send_preset(k))
            pb.addWidget(b, i // per, 1 + i % per)
            self.preset_btns[k] = b
        pb.setColumnStretch(per + 1, 1)
        self.role_box = {}
        for row, (lane, cap) in enumerate((('ambient', '앰비언트로 쓸 것'), ('highlight', '하이라이트로 쓸 것'))):
            pb.addWidget(QtWidgets.QLabel(cap), row, per + 2)
            cb = QtWidgets.QComboBox()
            cb.setToolTip('%s 로 쓸 프리셋. 고르면 아래 %s 타임라인이 그 프리셋 하나로 바뀜 (Ctrl+Z 로 되돌림)' % (cap, cap))
            for k, name, role, desc in PRESETS:
                cb.addItem(preset_label(k), k)
            cb.addItem('직접 고친 타임라인', None)
            cb.activated.connect(lambda i, lane=lane, cb=cb: self.use_preset(lane, cb.itemData(i)))
            pb.addWidget(cb, row, per + 3)
            self.role_box[lane] = cb

        # 가운데: 영상 + 효과 블럭 / 오른쪽 효과 조절
        left = QtWidgets.QWidget()
        ll = QtWidgets.QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(0)
        if self.video:
            self.video.load(TL.video_path({'video': TL.VIDEO_FILE}))
            ll.addWidget(self.video, 1)
        self.lamp = LampStrip()
        ll.addWidget(self.lamp)
        pal = QtWidgets.QWidget()
        pal.setObjectName('panel')
        pl = QtWidgets.QGridLayout(pal)
        pl.setContentsMargins(10, 8, 10, 8)
        pl.setHorizontalSpacing(6)
        pl.setVerticalSpacing(6)
        lab = QtWidgets.QLabel('효과 블럭\n(끌어서 아래에)')
        lab.setObjectName('dim')
        pl.addWidget(lab, 0, 0, 2, 1)
        self.tiles = {}
        per_row = (len(EFFECTS) + 2) // 3          # 세 줄 (노트북 1366 화면에 들어가게)
        for i, e in enumerate(EFFECTS):
            t = Tile(e[0], self.show_data)
            t.picked.connect(self.pick_fx)
            t.fire.connect(self.send_one)
            pl.addWidget(t, i // per_row, 1 + i % per_row)
            self.tiles[e[0]] = t
        pl.setColumnStretch(per_row + 1, 1)
        ll.addWidget(pal)
        self.insp = Inspector(self.show_data)
        right = QtWidgets.QWidget()
        right.setObjectName('panel')
        rl = QtWidgets.QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        cap = QtWidgets.QLabel('  효과 조절')
        cap.setStyleSheet('background:#1b1b1b;color:#8c8c8c;padding:6px 4px;border-bottom:1px solid #0e0e0e;')
        rl.addWidget(cap)
        rl.addWidget(self.insp, 1)
        right.setMinimumWidth(380)
        right.setMaximumWidth(460)
        mid = QtWidgets.QSplitter(Qt.Horizontal)
        mid.addWidget(left)
        mid.addWidget(right)
        mid.setStretchFactor(0, 1)
        mid.setStretchFactor(1, 0)
        mid.setSizes([1100, 400])

        # 아래: 타임라인
        self.tl = Timeline(self.show_data)
        self.tl.selected.connect(self.insp.set_block)
        self.tl.selected.connect(lambda s: self.pick_fx(None) if s else None)
        self.tl.changed.connect(self.edited)
        self.tl.willChange.connect(self.remember)
        self.tl.seek.connect(self.seek)
        self.tl.fire.connect(self.send_one)
        self.tl.viewChanged.connect(self._hbar)
        self.insp.changed.connect(self.edited)
        self.insp.willChange.connect(self.remember)
        self.insp.effectChanged.connect(self.effect_edited)
        self.insp.del_btn.clicked.connect(self.tl.delete_sel)
        head =QtWidgets.QHBoxLayout()
        head.setContentsMargins(10, 6, 10, 6)
        head.setSpacing(8)
        self.tc = QtWidgets.QLabel('0.0')
        self.tc.setObjectName('timecode')
        self.tc.setMinimumWidth(90)
        head.addWidget(self.tc)
        home = QtWidgets.QPushButton('|◀')
        home.setToolTip('처음으로')
        home.clicked.connect(lambda: self.seek(0.0))
        self.play_btn = QtWidgets.QPushButton('▶ 미리보기')
        self.play_btn.setToolTip('영상만 틀어 블럭 자리를 맞춰 봄. 줄조명에는 안 보냄 (스페이스바)')
        self.play_btn.setMinimumWidth(100)
        self.play_btn.clicked.connect(self.toggle_preview)
        head.addWidget(home)
        head.addWidget(self.play_btn)
        hint = QtWidgets.QLabel('블럭 끝을 잡고 늘리면 클립 시간 단위로  ·  두 번 누르면 그 효과만 줄조명에  ·  Delete 지우기  ·  Ctrl+Z 되돌리기')
        hint.setObjectName('dim')
        head.addSpacing(10)
        head.addWidget(hint)
        head.addStretch(1)
        head.addWidget(QtWidgets.QLabel('확대'))
        self.zoom = QtWidgets.QSlider(Qt.Horizontal)
        self.zoom.setRange(0, 100)
        self.zoom.setFixedWidth(120)
        self.zoom.valueChanged.connect(lambda v: self.tl.set_zoom(None if v == 0 else self.tl.fit_pps() * (1 + v / 6.0)))
        head.addWidget(self.zoom)
        fit = QtWidgets.QPushButton('전체 보기')
        fit.clicked.connect(lambda: self.zoom.setValue(0))
        head.addWidget(fit)
        self.hbar = QtWidgets.QScrollBar(Qt.Horizontal)
        self.hbar.valueChanged.connect(lambda v: (setattr(self.tl, 'sx', float(v)), self.tl.update()))
        bot = QtWidgets.QWidget()
        bot.setObjectName('panel')
        bl = QtWidgets.QVBoxLayout(bot)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(0)
        bl.addLayout(head)
        bl.addWidget(self.tl)
        bl.addWidget(self.hbar)

        main = QtWidgets.QSplitter(Qt.Vertical)
        main.addWidget(mid)
        main.addWidget(bot)
        main.setStretchFactor(0, 1)
        main.setStretchFactor(1, 0)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(top)
        lay.addWidget(pre)
        lay.addWidget(main, 1)

        for seq, fn in (('Space', self.toggle_preview), ('Ctrl+Z', self.undo), ('Ctrl+Y', lambda: self.undo(True)),
                        ('Ctrl+Shift+Z', lambda: self.undo(True))):
            sc = QtGui.QShortcut(QtGui.QKeySequence(seq), self)
            sc.activated.connect(fn)
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(20)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        self.pick_fx('fade')
        self.refresh()
        self.refresh_roles()
        if self.auto_box.isChecked():
            self.set_auto(True)
        else:
            self.show_tag_state('꺼짐')

    # ---- 폼포 태그 자동 재생
    def tag_settings(self):
        t = self.show_data['tag']
        url = self.tag_url.text().strip() or 'ws://localhost:8767'
        v = self.tag_rssi.value()
        changed = url != t['url']
        t.update(url=url, min_rssi=None if v <= -100 else v)
        save_show(self.show_data)
        if changed and t['auto']:
            self.tags.start(url)

    def set_auto(self, on):
        self.show_data['tag']['auto'] = bool(on)
        save_show(self.show_data)
        if on:
            self.tags.start(self.show_data['tag']['url'])
            self.auto_ambient()
        else:
            self.tags.stop()

    def auto_ambient(self):
        """자동일 때 아무것도 안 돌면 앰비언트를 틂 (켤 때, 보드가 붙을 때)."""
        if self.auto_box.isChecked() and self.bridge.ser is not None and not self.player.current:
            self.run('ambient')

    def show_tag_state(self, text):
        self.tag_text = text
        self.tag_lab.setText('태그: %s' % text if self.auto_box.isChecked() else '')

    def on_tag(self, epc, rssi):
        if not self.auto_box.isChecked():
            return
        mr = self.show_data['tag']['min_rssi']
        short = epc[-6:]
        if mr is not None and rssi is not None and rssi < mr:
            self.remote.note('태그 %s 약함 (%s < %s) - 무시' % (short, rssi, mr))
            return
        if self.player.current == 'highlight':
            self.remote.note('태그 %s - 하이라이트 도는 중이라 무시' % short)
            return
        if self.bridge.ser is None:
            self.tag_lab.setText('태그: %s 왔지만 보드 연결 안 됨' % short)
            return
        self.remote.note('태그 %s (rssi %s) - 하이라이트 시작' % (short, rssi))
        self.tag_lab.setText('태그: %s 올라옴 -> 하이라이트' % short)
        self.run('highlight', force_after=True)

    # ---- 고치기
    def pick_fx(self, k):
        for key, t in self.tiles.items():
            t.on = key == k
            t.update()
        if k:
            self.tl.select(None) if self.tl.sel else None
            self.insp.set_fx(k)

    def remember(self):
        self.history.append(json.loads(json.dumps(self.show_data['lanes'])))
        del self.history[:-100]
        self.future.clear()

    def undo(self, redo=False):
        src, dst = (self.future, self.history) if redo else (self.history, self.future)
        if not src:
            return
        dst.append(json.loads(json.dumps(self.show_data['lanes'])))
        self.show_data['lanes'].clear()
        self.show_data['lanes'].update(src.pop())
        self.tl.select(None)
        self.edited()

    def edited(self):
        save_show(self.show_data)
        self.tl.update()
        self._hbar()
        self.refresh()
        self.refresh_roles()

    # ---- 프리셋
    def refresh_roles(self):
        for lane, cb in self.role_box.items():
            k = lane_preset(self.show_data['lanes'][lane])
            cb.blockSignals(True)
            cb.setCurrentIndex(cb.findData(k) if k else cb.count() - 1)
            cb.blockSignals(False)

    def use_preset(self, lane, k):
        """앰비언트·하이라이트로 쓸 프리셋 고르기 -> 그 줄을 프리셋 하나로 바꿈."""
        if not k or lane_preset(self.show_data['lanes'][lane]) == k:
            self.refresh_roles()
            return
        self.remember()
        self.show_data['lanes'][lane] = preset_lane(k, lane)
        self.tl.select(None)
        self.edited()
        self.now_lab.setText('%s = %s' % (dict(LANES)[lane], preset_label(k)))

    def send_preset(self, k):
        """프리셋 단추: 돌던 것을 멈추고 그 효과를 한 번 보냄 (점멸기가 다음 신호까지 계속함)."""
        if self.player.current:
            self.stop()
        self.send_one(k)
        if self.bridge.ser is not None:
            self.now_lab.setText('보냄: %s  - 다음 신호까지 그대로' % preset_label(k))

    def effect_edited(self):
        save_show(self.show_data)
        for t in self.tiles.values():
            t.update()

    # ---- 재생 위치 · 미리보기
    def seek(self, t):
        self.tl.playhead = t
        self.tl.update()
        self.tc.setText('%.1f' % t)
        if self.video and not self.player.current:
            self.video.preview(TL.video_path({'video': TL.VIDEO_FILE}), min(t, TL.VIDEO_LEN - 0.05))
            if self.pv:
                self.pv = (time.monotonic(), t)
                if t < TL.VIDEO_LEN:
                    self.video.player.play()

    def toggle_preview(self):
        if self.pv:
            self.pv = None
            if self.video:
                self.video.player.pause()
            self.play_btn.setText('▶ 미리보기')
            return
        if self.player.current:
            return
        t = self.tl.playhead
        self.pv = (time.monotonic(), t)
        self.play_btn.setText('❚❚ 멈춤')
        if self.video and t < TL.VIDEO_LEN:
            self.video.preview(TL.video_path({'video': TL.VIDEO_FILE}), t)
            self.video.player.play()

    # ---- 줄조명으로 내보내기
    def compiled(self):
        return {k: TL.clean_timeline(compile_lane(self.show_data['lanes'][k], k), [a[0] for a in A.ACTIONS]) for k, _ in LANES}

    def run(self, lane, force_after=False):
        if not self.show_data['lanes'][lane]:
            self.remote.note('%s 타임라인이 비어 있음' % dict(LANES)[lane])
            self.now_lab.setText('%s 타임라인이 비어 있음 - 블럭을 끌어 넣으세요' % dict(LANES)[lane].split(' (')[0])
            return
        if self.pv:
            self.toggle_preview()
        self.player.timelines = self.compiled()
        back = self.back_box.isChecked() or force_after or self.auto_box.isChecked()
        after = 'ambient' if (lane == 'highlight' and back and self.show_data['lanes']['ambient']) else None
        self.stop_video()
        self.player.play(lane, after)
        self.tl.play_lane = lane

    def send_one(self, k):
        """멈춰 있을 때 효과 하나만 줄조명에 보내 보기 (효과 블럭·타임라인 블럭 두 번 누르기)."""
        name = FX[k][1]
        if self.player.current:
            self.now_lab.setText('내보내는 중에는 하나씩 보내 보기가 안 됨 - 멈춘 뒤 두 번 누르세요')
            return
        if self.bridge.ser is None:
            self.now_lab.setText('보드 연결 안 됨 - "%s" 못 보냄' % name)
            return
        self.single = getattr(self, 'single', 0) + 1
        ticket = self.single
        if k in ('on', 'off'):
            ok = self.remote.send_action(k, quiet=True)
        else:                               # 전원이 꺼져 있으면 켜기만 받으므로 먼저 켜고 0.3초 뒤 보냄
            ok = self.remote.send_action('on', quiet=True)
            QtCore.QTimer.singleShot(300, lambda: self.single == ticket and not self.player.current and self.remote.send_action(k, quiet=True))
        self.remote.note('보내 보기: %s (리모컨 %s)' % (name, FX[k][2]))
        self.now_lab.setText('보내 봄: %s  (리모컨 %s)%s' % (name, FX[k][2], '' if ok else ' - 보내기 실패'))

    def stop(self):
        self.player.stop()
        self.stop_video()
        self.tl.play_lane = None
        self.tl.update()
        self.now_lab.setText('멈춰 있음 (조명은 마지막 상태 그대로)')

    def stop_video(self):
        if self.video:
            self.video.stop()
        self.video_started = False

    def update_lamp(self):
        lane = self.player.current or (self.tl.sel[0] if self.tl.sel else 'highlight')
        t = self.player.position() if self.player.current else self.tl.playhead
        if lane == 'ambient' and self.player.current:
            t %= max(1e-6, self.player.timelines[lane]['length'])
        self.lamp.set_gb(*lane_levels(self.show_data['lanes'].get(lane, []), t))

    def tick(self):
        self.update_lamp()
        cur = self.player.current
        if cur:
            if cur == 'highlight' and self.video:
                if not self.video_started:
                    self.video.start(TL.video_path({'video': TL.VIDEO_FILE}))
                    self.video_started = True
                elif self.video.playing():
                    want = self.video.pos()
                    if abs(self.player.position() - want) > 0.1:
                        self.player.t0 = self.player.clock() - want
            elif self.video_started:
                self.stop_video()
            sent = self.player.tick()
            if sent and sent[1][3]:
                self.remote.note('%s %5.1f초  %s' % (dict(LANES)[sent[0]].split(' (')[0], sent[1][0], self.remote.button_name(sent[1][1])))
            cur = self.player.current
            if not cur:
                self.stop()
                return
            pos = self.player.position()
            self.tl.play_lane = cur
            self.tl.playhead = pos
            self.tc.setText('%.1f' % pos)
            self.tl.update()
            self.now_lab.setText('%s 내보내는 중  %.1f / %.1f초' % (dict(LANES)[cur].split(' (')[0], pos, self.player.timelines[cur]['length']))
        elif self.pv:
            c0, t0 = self.pv
            t = t0 + time.monotonic() - c0
            if self.video and self.video.player.playbackState() == A.QtMultimedia.QMediaPlayer.PlayingState and self.video.pos() > 0.05:
                t = self.video.pos()
                self.pv = (time.monotonic() - (t - t0), t0)
            if t >= self.tl.total():
                self.toggle_preview()
                return
            self.tl.playhead = t
            self.tc.setText('%.1f' % t)
            if self.tl.pps:
                x = self.tl.t2x(t)
                if x > self.tl.width() - 30:
                    self.tl.sx += (self.tl.width() - HEAD_W) * 0.7
                    self.tl.clamp()
            self.tl.update()

    def on_acked(self, ok, text):
        """보낸 신호마다 보드 답: 답이 오면 USB 쪽은 정상, 그래도 줄조명이 그대로면 송신 전구 쪽."""
        if ok:
            self.ack_text = '보드가 보낸 신호 %d개' % self.bridge.sent_ok
        else:
            self.ack_text = '%s - 신호가 안 나갔을 수 있음' % text
            self.now_lab.setText(self.ack_text)
        self.refresh()

    def refresh(self):
        br = self.bridge
        ok = br.ser is not None
        for b in (self.hl_btn, self.amb_btn):
            b.setEnabled(ok)
        if not ok:
            text = '보드 연결 안 됨'
            self.ack_text = ''
        elif getattr(br, 'alive', True):
            text = '보드 연결됨 %s' % getattr(br, 'port', '')
            if self.ack_text and br.sent_ok:
                text += ' · 보낸 신호 %d개 확인' % br.sent_ok
        elif time.monotonic() - getattr(br, 'opened_at', 0) < br.ID_WAIT:
            text = '%s 열림 · 보드 확인 중' % br.port
        else:
            text = '%s 보드 응답 없음' % br.port
            self.now_lab.setText('%s 는 열렸지만 중계 보드가 답하지 않음 - 리모컨 설정에서 다른 포트를 고르거나 USB 를 다시 꽂으세요' % br.port)
        self.board_lab.setText(text)
        self.board_lab.setToolTip(text)

    def _hbar(self):
        mx = int(max(0.0, self.tl.content_w() - self.tl.width()))
        self.hbar.blockSignals(True)
        self.hbar.setRange(0, mx)
        self.hbar.setPageStep(max(1, self.tl.width()))
        self.hbar.setValue(int(self.tl.sx))
        self.hbar.blockSignals(False)
        self.hbar.setVisible(mx > 0)

    def closeEvent(self, e):
        self.tags.stop()
        self.player.stop()
        self.remote.bridge.close()
        self.rdlg.close()
        self.remote.close()
        super().closeEvent(e)


def main():
    app = QtWidgets.QApplication(sys.argv)
    uistyle.apply_style(app)
    w = Editor()
    w.resize(1500, 940)
    w.show()
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
