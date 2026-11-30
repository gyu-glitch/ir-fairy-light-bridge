# -*- coding: utf-8 -*-
"""타임라인: 정해진 시각에 리모컨 버튼을 대신 눌러 주는 순서표.

타임라인 두 개(앰비언트 / 하이라이트)를 timelines.json 에 저장한다.
  앰비언트   : 평소에 계속 도는 것 (반복)
  하이라이트 : 버튼을 누르면 한 번 재생하고, 끝나면 앰비언트로 돌아감

재생기는 화면과 따로 떼어 놓았다(TimelinePlayer). 시계와 보내는 함수를 밖에서 넣어 주므로 보드 없이 점검할 수 있다.
"""
import json
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__import__('sys').executable if getattr(__import__('sys'), 'frozen', False) else __file__))  # exe 로 묶으면 exe 옆
TIMELINES_PATH = os.path.join(HERE, 'timelines.json')
TL_KEYS = ('ambient', 'highlight')
TL_NAMES = {'ambient': '앰비언트', 'highlight': '하이라이트', 'preview': '프리셋 미리보기'}

# 한 명령을 보드가 내보내는 데 걸리는 시간보다 조금 길게. 이보다 촘촘한 줄은 뒤로 밀려 차례대로 나간다.
MIN_GAP = 0.09


def _tl(length, loop, steps):
    return {'length': length, 'loop': loop, 'steps': [list(r) + [1, 0] if len(r) == 3 else list(r) for r in steps]}


# 11/25 웹캠으로 묶음별 밝기를 재서 알아낸 점멸기 성질 (프리셋은 전부 이것에 맞춰 짬)
#  묶음 A = R 버튼으로 켜지는 쪽, 묶음 B = G 버튼으로 켜지는 쪽. 선 색과 버튼 색은 다름.
#  - 모드가 바뀌는 신호(정지 색 <-> FADE, 정지 색끼리, W 로 멈추기)를 받으면 0.06초쯤 완전히 꺼짐 -> 전환 깜빡임의 원인
#  - FADE 중에 FADE 를 다시 누르는 것은 꺼짐 없음. 늘 처음(A 만 켜짐)부터 다시 돎 -> A 만일 때 누르면 티 안 남
#  - 밝기 버튼은 누를 때마다 깊게 깜빡이고 FADE 중에는 먹지 않음. FADE 는 늘 최대 밝기. ON/OFF 는 바로 켜고 꺼짐
#  - 꺼진(OFF) 상태에서는 ON 말고는 안 먹음 -> 프리셋은 늘 ON 부터
#  - 혼자 남은 묶음이 꺼질 때 끝이 급하게 꺼져 보임 -> 다른 묶음이 켜져 있을 때 꺼지게 짬
#  - FADE = SMOOTH. 누른 뒤 시각 (배선별, 초록 선 = B 버튼 채널):
#    초록 없음      : 0~3 A만 / 3~5.5 B 켜짐 / 5.8~8 A 꺼짐 / 8~15.5 B만 / 15.5~17.5 B 꺼짐 / 17.5~23 어둠 / 23~25.5 A 켜짐 / 25.5~33 A만
#    초록 L1(B 쪽)  : 0~3 A만 / 3~5.5 B 켜짐 / 5.8~8 A 꺼짐 / 8~23 B만 / 23~25.5 A 켜짐 / 25.5~28 B 꺼짐 / 28~33 A만  (11/25 실측)
#    초록 L2(A 쪽)  : 0~3 A만 / 3~5.5 B 켜짐 / 5.8~8 A 꺼짐 / 8~13 B만 / 13~15.5 A 켜짐 / 15.5~17.5 B 꺼짐 / 17.5~33 A만 (11/25 실측, 최종 배선)
#    -> 17.5 초 이후 A 만일 때 다시 걸면 티 안 남. 18초 주기가 서서히만 교차하는 가장 빠른 간격
#    모두 약 30초마다 반복
#    11/25 저녁 다시 잼: B 가 다 꺼지는 건 17.8초 -> 서서히 교차의 가장 짧은 간격은 18.6초(CROSS_MIN)
#  - FADE 는 어느 상태(FADE 중, 정지 A만/B만/양쪽)에서 걸어도 늘 'A 만' 부터 시작 (11/25 저녁 실측)
#    -> B 가 켜져 있을 때 걸면 B 가 툭 꺼짐(0.03초 안에). 4~6초 숨쉬기, 9초 넘기기는 다시 걸 때마다 툭 끊겨 뺐다
#  - 'A 만' 구간(누른 뒤 0~3초)에 2초마다 다시 걸면 A 만 켜진 채로 꺼짐·끊김 없이 머묾 (11/25 저녁 실측, HOLD_STEP)
#    -> 서서히 움직이는 효과의 빠르기는 '교차 사이에 A 에서 쉬는 길이' 로만 바꿀 수 있음. 교차 자체(약 15초)는 못 바꿈
#  - 정지 상태끼리 바꾸기(R = A 만, G = B 만, W = 양쪽): 0.25초 간격까지 빠짐없이 따라옴(0.22 부터 빠짐), 바꾸는 순간 1프레임 안팎 꺼짐
#    -> 딱 바뀌는 전환에는 묻힘. 색 버튼 중간 밝기(묶음마다 4단계)는 단계마다 꺼짐이 보여 페이드로는 못 씀
#  - OFF / ON 반복: 0.3초 간격까지 따라옴. OFF 중에는 ON 말고는 무시, ON 하면 꺼지기 전 상태로 돌아옴
#  - 초록 L2 배선에서는 B 버튼도 A 를 켬(둘 다 꺼지는 색 버튼 없음) -> 어둠은 OFF / ON 으로만
# 서서히 움직이는 부분은 FADE, 속도를 정하는 부분은 정지 상태 바꾸기(패턴)로 짠다.

FAST_GAP = 0.25     # 정지 상태 바꾸기의 가장 짧은 간격 (11/25 실측)

# 패턴: 차례대로 되풀이할 버튼. 'base' 는 패턴 시작 전에 한 번 거는 상태
# 'min' = 눈 부담 때문에 정한 가장 짧은 간격 (11/25 카메라 판정: 전체 밝기가 1초에 2번 넘게 확 바뀌면 부담, 3번이면 위험)
#   좌우 교대는 전체 밝기가 그대로라 짧게 가능, 양쪽 <-> 한쪽은 전체가 절반씩 바뀌고, 끄고 켜기는 전체가 통째로 바뀜
#   정지 상태를 바꿀 때마다 0.03~0.07초 완전히 꺼짐(11/25 반복 측정): 좌 <-> 우 는 전환에 묻히지만, 양쪽 <-> 한쪽은 켜져 있던 묶음이 깜빡여 보임
#   FADE 다시 걸기는 언제 눌러도 꺼짐 없이 'A 만' 으로 넘어가지만, B 가 켜져 있으면 B 가 툭 꺼짐
#     -> 18.6초 이상(서서히 교차만) 또는 2.5초 이하(A 에 머물기)로만 씀
PATTERNS = {
    '서서히 교차 반복 (FADE 다시 걸기)': {'keys': ['fade'], 'min': 18.6},
    'A 에 머물기 (FADE 2초마다)': {'keys': ['fade'], 'min': 1.0, 'max': 2.5},
    '좌우 교대': {'keys': ['l1', 'l2'], 'min': 0.3},
    '좌 - 양쪽 - 우 - 양쪽': {'keys': ['l1', 'both', 'l2', 'both'], 'min': 1.0},
    '양쪽 - 좌 - 양쪽 - 우': {'keys': ['both', 'l1', 'both', 'l2'], 'min': 1.0},
    '양쪽 깜빡 (끄고 켜기)': {'base': 'both', 'keys': ['off', 'on'], 'min': 0.7},
    '좌만 깜빡 (끄고 켜기)': {'base': 'l1', 'keys': ['off', 'on'], 'min': 0.7},
    '우만 깜빡 (끄고 켜기)': {'base': 'l2', 'keys': ['off', 'on'], 'min': 0.7},
}
PATTERN_NOTES = {'l1': '좌(A)', 'l2': '우(B)', 'both': '양쪽', 'off': '끔', 'on': '켬', 'fade': 'FADE'}


def pattern_rows(name, start, duration, gap_start, gap_end=None):
    """패턴을 [시각, 버튼, 메모, 1, 0] 줄들로 풀어 준다. 간격은 처음 -> 끝으로 고르게 바뀜 (점점 빠르게/느리게)."""
    pat = PATTERNS[name]
    gap_end = gap_start if gap_end is None else gap_end
    lo = max(FAST_GAP, pat.get('min', FAST_GAP))
    hi = pat.get('max', 1e9)
    rows, t, i = [], float(start), 0
    if pat.get('base'):
        rows.append([round(t, 2), 'on', '켜기', 1, 0])
        rows.append([round(t + lo, 2), pat['base'], '%s %s 시작' % (name, PATTERN_NOTES[pat['base']]), 1, 0])
        t += 2 * lo
    end = start + duration
    keys = pat['keys']
    while t < end - 1e-6:
        k = keys[i % len(keys)]
        note = ('%s (간격 %.2f -> %.2f초)' % (name, gap_start, gap_end)) if i == 0 else ''
        rows.append([round(t, 2), k, note, 1, 0])
        frac = (t - start) / duration if duration > 0 else 1.0
        t += min(hi, max(lo, gap_start + (gap_end - gap_start) * frac))
        i += 1
    if keys[(i - 1) % len(keys)] == 'off':          # 꺼진 채로 끝나지 않게
        rows.append([round(t, 2), 'on', '다시 켬', 1, 0])
    return rows


def _join(*parts):
    """여러 조각을 시각 순으로 잇고, 이음매에서 너무 붙은 줄은 0.3초 간격이 되게 뒤로 민다."""
    out = []
    for p in parts:
        out += [list(r) for r in p]
    out.sort(key=lambda r: r[0])
    for prev, cur in zip(out, out[1:]):
        if cur[0] < prev[0] + FAST_GAP + 0.05:
            cur[0] = round(prev[0] + FAST_GAP + 0.05, 2)
    return out


CROSS_MIN = 18.6    # 서서히 교차를 다시 걸 수 있는 가장 짧은 간격 (B 가 다 꺼진 뒤)
HOLD_STEP = 2.0     # A 에 머물 때 FADE 다시 거는 간격 (B 가 차오르기 전, 3초 안)


def _fade_seq(t0, items):
    """서서히 움직이는 부분. items = [('cross', 다음까지 초) | ('hold', 초)].
    cross: FADE 를 걸어 A -> B -> A 한 바퀴(다음까지 18.6초 이상). 28초 넘게 비면 A 에 머물게 채움.
    hold : 2초마다 FADE 를 다시 걸어 A 만 켜진 채 머묾.  돌려주는 값: (줄들, 끝난 시각)"""
    rows, t = [], float(t0)

    def hold(a, b, note):
        k = a
        while k < b - 0.5 - 1e-6:
            rows.append([round(k, 2), 'fade', note if k == a else '', 1, 0])
            k += HOLD_STEP

    for kind, sec in items:
        if kind == 'hold':
            hold(t, t + sec, 'A 에 머물기 %.0f초' % sec)
        else:
            assert sec >= CROSS_MIN - 1e-6, sec
            rows.append([round(t, 2), 'fade', '서서히 교차 (A 에서 %.0f초 쉼)' % (sec - 14.8), 1, 0])
            if sec > 28:
                hold(t + CROSS_MIN, t + sec, '')
        t += sec
    return rows, round(t, 2)


def _lr(start, duration, gap_start, gap_end):
    """좌우 교대. 'A 만' 에서 들어가 좌(A)로 끝나게 해, 앞뒤 FADE 와 이어질 때 깜빡임 한 번 말고는 티 안 나게."""
    rows = pattern_rows('좌우 교대', start, duration, gap_start, gap_end)
    if rows[-1][1] == 'l2':
        rows.append([round(rows[-1][0] + max(FAST_GAP + 0.05, gap_end), 2), 'l1', '좌(A)로 끝냄', 1, 0])
    return rows, rows[-1][0]


# ---- 영상에 맞춘 하이라이트 (11/26, 영상 = video\하이라이트_영상_65초_ver1.mp4, 세 화면 합본 65초)
# 연출 기준 = 영상 내용 (11/26 사용자 "그냥 같이 틀라는게 아니라 영상 내용 보고 연출 맞추라고"):
#   곰이 방을 옮겨 다니며 그 방에 불이 들어옴. 가운데(받는 방) 0~12 -> 오른쪽(작업실) 15~41, 21~28 빛 구름, 37.2 종 울림
#   -> 가운데 41~45 -> 46 가운데 어두워짐 -> 왼쪽(창구) 47~51 밝아짐, 51 곰이 흐려짐 -> 가운데 57~64 손 흔듦
#   => 방에 불이 들어올 때 줄조명이 차오르고(B 차오름 = 반 -> 가득), 장면이 가라앉을 때 반으로.
#   딱 바뀌는 건 장면이 확 바뀌는 네 번뿐(구름 뜸·구름 사라짐·종·곰 떠남). 좌우 바꾸기·끄고 켜기·빠른 되풀이 없음
#   (첫 판의 발소리 좌우 바꾸기 등은 "껌뻑거림" 으로 뺌)
# 시각은 영상 기준(초). 영상 장면·화면별 밝기·소리는 11/26 분석
VIDEO_FILE = os.path.join('video', '하이라이트_영상_65초_ver1.mp4')     # 앱 폴더 기준
VIDEO_PRE = 0.3     # 시작(켜기) 뒤 영상이 시작할 때까지 = 첫 FADE
VIDEO_LEN = 65.0
# FADE 를 건 뒤: B 차오름 3~5.5 / 양쪽 5.5~8 / B 만 8~13 / A 차오름 13~15.2 / 양쪽 15.2~16 / B 꺼짐 16~17.8 / 그 뒤 A 만
# 11/26 둘째 판(W 로 딱 가득 4번)도 "여전히 너무 껌뻑거림" -> 정지 버튼은 바뀔 때마다 0.05초 꺼짐이 보여 전부 뺌.
#   FADE 만: 한 번 걸면 +3~5.5 B 차오름(가득), +13~15.2 A 차오름(가득) 두 번 밝아짐. 18.6초마다 다시 걸어
#   이 두 번이 '방에 불 들어오는 때'에 오게 시각을 맞춤 (차오름 가운데 = 건 뒤 4.3초, 14.1초)
# 셋째 판(FADE 만, 18.6초마다 다시 걸기)도 "씬이랑 연동이 하나도 안 됨, 30초쯤 펑에 효과 없음, 중간중간 껌뻑" (11/26 사용자 시연 카메라):
#   FADE 를 한 바퀴(30.3초) 안 돌았을 때 다시 걸면 전체가 한 프레임 20% 꺼짐 -> 이유 없는 때 껌뻑. 앰비언트처럼 30.3초마다 걸면 꺼짐 없음
# 넷째 판 원칙: 툭 바뀌는 건 영상에서 무슨 일이 일어나는 순간에만. 그 사이는 한 번 건 FADE 가 혼자 돌게 둠
#   (W = 양쪽 가득으로 '펑', FADE = 반으로 내려앉음. W 로 바뀔 때 0.05초 꺼짐은 펑 소리와 겹쳐 터지는 느낌이 됨)
# 다섯째 판 (11/26 사용자 "켜질 때는 확 켜져도 되는데 어두워질 때는 디밍으로", "여전히 연출맛이 없다"):
#   - 어두워지는 건 FADE 안의 서서히 꺼짐(A 꺼짐 5.8~8, B 꺼짐 16~17.8)밖에 없음. W(양쪽)는 확 켜지지만 빠져나올 때
#     FADE 를 걸면 B 가 툭 꺼짐 -> 못 씀. FADE 를 B 가 켜져 있을 때 거는 것도 B 가 툭 꺼져 못 씀
#   - FADE 다시 걸기는 시각과 상관없이 절반쯤 한 프레임 15~25% 꺼짐 (11/25·26 기록 전부 다시 봄) -> 거는 횟수를 최소로
#   => FADE 를 세 번만 걸어(전부 B 가 꺼진 'A 만' 일 때) 서서히 차오르는 여섯 번이 장면 절정에 오게 맞춤
#   차오름: 건 뒤 3~5.5 (B), 13~15.2 (A). 가라앉음: 5.8~8 (A), 16~17.8 (B)
#   누를 때 앰비언트의 B 가 켜져 있으면 B 가 다 가라앉을 때까지(최대 약 15초) 기다렸다가 영상과 함께 시작 (툭 꺼지지 않게)
VIDEO_CUES = [
    (-0.3, 'on', '켜기 (꺼져 있을 때 대비, 켜져 있으면 변화 없음)'),
    (0.0, 'fade', '가운데 방 곰: 빛 구슬이 생길 때(3~5.5) 차오름 -> 서서히 반 -> 오른쪽 방에 불 들어오고 쿵(13~15.6) 차오름 -> 서서히 반'),
    (22.8, 'fade', '빛 구름이 커지며 차올라 펑(28.3) 에 가득 -> 편지 쏟아지며 서서히 반 -> 종 울리고 다들 들뜰 때(35.8~38.8) 차오름 -> 서서히 반'),
    (42.5, 'fade', '왼쪽 창구에 불 들어올 때(45.5~48.3) 차오름 -> 곰이 흐려지며 서서히 반 -> 가운데 방으로 돌아올 때(55.5~58.5) 차오름 -> 서서히 반'),
]
VIDEO_END = 67.5    # 영상 기준. 끝나면 앰비언트 (42.5 에 건 FADE 가 'A 만' 일 때라 툭 꺼짐 없음)


# 영상 장면 (영상 기준 초, 11/26 프레임·화면별 밝기로 나눔) - 타임라인 '장면' 줄에 보임
VIDEO_SCENES = [
    (0.0, '가운데 방: 곰과 빛 구슬'),
    (12.4, '곰이 오른쪽으로 걸어감'),
    (15.6, '쿵 - 오른쪽 작업실, 친구들'),
    (20.5, '빛 구름이 생김'),
    (28.0, '펑 - 구름 터지고 편지 쏟아짐'),
    (30.4, '편지 쓰기 (조용)'),
    (37.2, '종 울림 - 다들 들뜸'),
    (41.0, '가운데 방: 곰'),
    (45.5, '어두워짐'),
    (46.6, '쿵 - 왼쪽 창구에 불'),
    (51.0, '곰이 흐려짐'),
    (57.0, '가운데 방으로 돌아와 손 흔듦'),
]

# ---- 예상 밝기 계산 (타임라인 그림용). 초록 L2 배선 실측 (11/25)
SIM_DT = 0.05
_STATIC_AB = {'l1': (1.0, 0.0), 'l2': (0.0, 1.0), 'both': (1.0, 1.0), 'blue': (1.0, 0.0), 'yellow': (1.0, 1.0)}


def _ss(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def fade_ab(p):
    """FADE 누른 뒤 p 초의 (A, B) 밝기 0~1."""
    p = p % 30.3
    if p < 3.0: return 1.0, 0.0
    if p < 5.5: return 1.0, _ss((p - 3.0) / 2.5)
    if p < 5.8: return 1.0, 1.0
    if p < 8.0: return 1.0 - _ss((p - 5.8) / 2.2), 1.0
    if p < 13.0: return 0.0, 1.0
    if p < 15.2: return _ss((p - 13.0) / 2.2), 1.0
    if p < 16.0: return 1.0, 1.0
    if p < 17.8: return 1.0, 1.0 - _ss((p - 16.0) / 1.8)
    return 1.0, 0.0


def simulate(tl, start='l1'):
    """타임라인을 틀었을 때 묶음 A, B 예상 밝기. 시작은 앰비언트(A 만) 상태로 봄.
    돌려주는 값: (시각들, A, B, 표시들[(시각, 'drop'|'blink', 설명)])
      drop  = 툭 어두워짐 (사용자 규칙: 어두워질 땐 서서히) / blink = 한 프레임 껌뻑일 수 있음 (모드 바뀜, FADE 다시 걸기)"""
    L = float(tl.get('length', 1.0))
    n = int(L / SIM_DT) + 1
    ev = [(r[0], r[1]) for r in expand(tl)]
    power, mode, ft = True, start, 0.0

    def cur(t):
        if not power:
            return 0.0, 0.0
        if mode == 'fade':
            return fade_ab(t - ft)
        return _STATIC_AB.get(mode, (1.0, 1.0))

    tt = np.arange(n) * SIM_DT
    a, b = np.zeros(n), np.zeros(n)
    flags, j = [], 0
    for i, t in enumerate(tt):
        while j < len(ev) and ev[j][0] <= t + 1e-9:
            et, k = ev[j]
            a0, b0 = cur(et)
            if k == 'off':
                power = False
            elif k == 'on':
                power = True
            elif power and k == 'fade':
                if mode == 'fade' and 0.5 < (et - ft) % 30.3 < 30.0:
                    flags.append((et, 'blink', 'FADE 를 한 바퀴(30.3초) 전에 다시 걸면 한 프레임 껌뻑일 수 있음'))
                elif mode != 'fade':
                    flags.append((et, 'blink', '모드가 바뀌며 0.05초 꺼짐'))
                mode, ft = 'fade', et
            elif power and k in _STATIC_AB or (power and k not in ('bright_up', 'bright_down')):
                if mode != k:
                    flags.append((et, 'blink', '모드가 바뀌며 0.05초 꺼짐'))
                mode = k
            a1, b1 = cur(et)
            if a1 < a0 - 0.3 or b1 < b0 - 0.3:
                flags.append((et, 'drop', '툭 어두워짐 (어두워질 땐 서서히여야 함)'))
            j += 1
        a[i], b[i] = cur(t)
    # 같은 자리 표시는 빨강 하나만
    seen, out = {}, []
    for f in flags:
        k = round(f[0], 2)
        if k not in seen or f[1] == 'drop':
            seen[k] = f
    out = sorted(seen.values())
    return tt, a, b, out


def video_timeline():
    steps = [[round(t + VIDEO_PRE, 2), k, n, 1, 0] for t, k, n in VIDEO_CUES]
    return {'length': round(VIDEO_END + VIDEO_PRE, 2), 'loop': False, 'steps': steps,
            'video': VIDEO_FILE, 'video_at': VIDEO_PRE}


SMOOTH = '매끈 (11/25 저녁 카메라 판정: 툭 끊김 0, 순간 꺼짐 0)'
SNAP = '딱딱 바뀜 (11/25 저녁 카메라 판정: 눈 부담 없음, 좌우 바뀔 때마다 0.03초쯤 어둠)'
_R2 = _fade_seq(0.3, [('cross', CROSS_MIN), ('cross', CROSS_MIN), ('cross', 18.65)])
_R3 = _fade_seq(0.3, [('cross', 26.0), ('cross', 22.0), ('cross', CROSS_MIN), ('cross', 18.65)])
_R5 = _fade_seq(0.0, [('cross', CROSS_MIN), ('cross', 24.0), ('cross', CROSS_MIN), ('cross', 27.0)])
_R6 = _fade_seq(0.3, [('cross', CROSS_MIN), ('cross', 23.0), ('cross', 28.0), ('cross', 18.65)])
_R7 = _fade_seq(0.3, [('hold', 12.0), ('cross', CROSS_MIN), ('cross', CROSS_MIN), ('cross', 18.65)])
_R8 = _fade_seq(0.0, [('cross', CROSS_MIN), ('cross', 40.0)])
_L11, _e11 = _lr(1.3, 12.0, 1.5, 0.5)
_L12, _e12 = _lr(19.3, 8.0, 1.0, 0.5)
_L13, _e13 = _lr(1.3, 14.0, 0.5, 1.6)
_L14a, _e14a = _lr(19.3, 4.0, 0.7, 0.7)
_L14b, _e14b = _lr(_e14a + 1.0 + 19.0, 4.0, 0.7, 0.7)

PRESETS = [
    {'name': '하이라이트 - 영상 맞춤 65초 (ver1)', 'look': '영상 장면에 맞춰 딱 바뀜과 서서히 교차를 섞음', 'wiring': '초록 L2 (최종)', 'role': 'highlight',
     'desc': 'FADE 세 번으로 서서히 차오름 여섯 번을 장면 절정(빛 구슬, 오른쪽 방 쿵, 구름 펑, 종, 왼쪽 창구, 가운데 방 귀환)에 맞춤. 어두워지는 건 전부 서서히. 앰비언트 B 가 켜져 있을 때 누르면 B 가 가라앉을 때까지(최대 약 15초) 기다렸다 영상과 함께 시작',
     'tl': video_timeline()},
    {'name': '고요 - A 만 켜 둠 (움직임 없음)', 'look': '움직임 없음, 신호 한 번만 보냄', 'wiring': '모든 배선', 'role': 'ambient',
     'desc': '평소엔 A 만 반 밝기로 가만히 켜 둠 -> 하이라이트의 차오름이 또렷하게 보임 (11/26: 앰비언트도 FADE 로 돌면 하이라이트를 눌러도 '
             '"아무것도 안 바뀌는 수준"). B 가 꺼져 있어 하이라이트를 누르면 기다림 없이 바로 시작',
     'tl': _tl(1.0, False, [[0.0, 'on', '켜기 (켜져 있으면 변화 없음)'], [0.3, 'l1', 'A 만 (하이라이트 끝은 B 가 꺼진 뒤라 툭 꺼짐 없음)']])},
    {'name': '순환 - FADE 그대로', 'look': SMOOTH, 'wiring': '모든 배선', 'role': 'ambient',
     'desc': '점멸기 FADE 그대로의 느낌. A 에서 15초 쉬고 서서히 A -> B -> A. 30초마다 A 만일 때 다시 걸어 어디쯤 도는지 앱이 앎',
     'tl': _tl(30.3, True, [[0.0, 'on', '켜기 (켜져 있으면 아무 변화 없음)'], [0.3, 'fade', 'FADE 걸기 (A 만일 때라 티 안 남)']])},
    {'name': '순환 - 빠른 교차', 'look': SMOOTH, 'wiring': '초록 L2 (최종)', 'role': 'ambient',
     'desc': 'A 에서 쉬는 시간을 4초로 줄여 18.6초마다 A -> B -> A 서서히 교차',
     'tl': _tl(CROSS_MIN, True, [[0.0, 'fade', 'B 가 다 꺼진 뒤 FADE 다시 (티 안 남)']])},
    {'name': '순환 - 느긋한 교차 24초', 'look': SMOOTH, 'wiring': '초록 L2 (최종)', 'role': 'ambient',
     'desc': 'A 에서 9초 쉬고 서서히 교차. 24초마다',
     'tl': _tl(24.0, True, [[0.0, 'fade', '서서히 교차 (A 에서 9초 쉼)']])},
    {'name': '순환 - 쉬는 길이가 바뀌며 교차', 'look': SMOOTH, 'wiring': '초록 L2 (최종)', 'role': 'ambient',
     'desc': 'A 에서 쉬는 시간이 4초 -> 9초 -> 4초 -> 12초로 바뀌어 기계처럼 일정하지 않게. 약 88초마다 반복',
     'tl': _tl(_R5[1], True, _R5[0])},
    {'name': '순환 - 길게 쉬고 두 번 교차', 'look': SMOOTH, 'wiring': '초록 L2 (최종)', 'role': 'ambient',
     'desc': '서서히 교차 두 번 연달아 -> A 만 켜진 채 약 25초 멈춤. 약 59초마다 반복',
     'tl': _tl(_R8[1], True, _R8[0])},
    {'name': '하이라이트 - 빠른 교차 세 번', 'look': SMOOTH, 'wiring': '초록 L2 (최종)', 'role': 'highlight',
     'desc': 'A -> B -> A 서서히 교차를 쉼 없이(18.6초마다) 세 번, A 만일 때 끝나 앰비언트로 티 안 나게 넘어감',
     'tl': _tl(_R2[1], False, [[0.0, 'on', '켜기', 1, 0]] + _R2[0])},
    {'name': '하이라이트 - 점점 빠르게', 'look': SMOOTH, 'wiring': '초록 L2 (최종)', 'role': 'highlight',
     'desc': 'A 에서 쉬는 시간이 11초 -> 7초 -> 4초로 줄어 교차가 점점 잦아짐, A 만일 때 끝남',
     'tl': _tl(_R3[1], False, [[0.0, 'on', '켜기', 1, 0]] + _R3[0])},
    {'name': '하이라이트 - 점점 느려지며 가라앉음', 'look': SMOOTH, 'wiring': '초록 L2 (최종)', 'role': 'highlight',
     'desc': '쉼 없이 교차 -> A 에서 8초 쉼 -> 13초 쉼 -> 마지막 교차. 점점 느긋해짐',
     'tl': _tl(_R6[1], False, [[0.0, 'on', '켜기', 1, 0]] + _R6[0])},
    {'name': '하이라이트 - 멈췄다가 연달아 교차', 'look': SMOOTH, 'wiring': '초록 L2 (최종)', 'role': 'highlight',
     'desc': 'A 만 켜진 채 12초 멈춤 -> 쉼 없이 서서히 교차 세 번. 멈춤 뒤 풀리는 느낌',
     'tl': _tl(_R7[1], False, [[0.0, 'on', '켜기', 1, 0]] + _R7[0])},
    # ---- 정지 상태 바꾸기로 빠르기를 정하는 패턴. 'A 만' 에서 들어가 좌(A)로 끝낸 뒤 FADE 로 돌아감 (양쪽 켜기는 반쪽이 깜빡여 뺌)
    {'name': '좌우 교대 - 1초', 'look': SNAP, 'wiring': '초록 L2 (최종)', 'role': 'ambient',
     'desc': '좌, 우가 1초마다 딱 바뀜. 반복',
     'tl': _tl(2.0, True, [[0.0, 'l1', '좌(A)'], [1.0, 'l2', '우(B)']])},
    {'name': '하이라이트 - 교대 가속 후 서서히', 'look': SNAP, 'wiring': '초록 L2 (최종)', 'role': 'highlight',
     'desc': '좌우 교대가 1.5초 -> 0.5초로 점점 빨라짐(12초) -> 좌에서 멈춘 뒤 FADE 로 서서히',
     'tl': _tl(round(_e11 + 2.0, 2), False, _join([[0.0, 'on', '켜기', 1, 0], [0.3, 'fade', 'A 만', 1, 0]], _L11,
                                                [[round(_e11 + 1.0, 2), 'fade', 'FADE 로 돌아감 (서서히 교차 시작)', 1, 0]]))},
    {'name': '하이라이트 - 서서히 교차 뒤 빠른 교대', 'look': SNAP, 'wiring': '초록 L2 (최종)', 'role': 'highlight',
     'desc': 'FADE 로 서서히 한 번 교차 -> 좌우 교대 1초 -> 0.5초로 빨라짐(8초) -> 좌에서 멈춘 뒤 FADE',
     'tl': _tl(round(_e12 + 2.0, 2), False, _join([[0.0, 'on', '켜기', 1, 0], [0.3, 'fade', '서서히 교차', 1, 0]], _L12,
                                                [[round(_e12 + 1.0, 2), 'fade', 'FADE 로 돌아감', 1, 0]]))},
    {'name': '하이라이트 - 교대 느려지며 가라앉음', 'look': SNAP, 'wiring': '초록 L2 (최종)', 'role': 'highlight',
     'desc': '좌우 교대 0.5초 -> 1.6초로 점점 느려짐(14초) -> 좌에서 멈춘 뒤 FADE 로 서서히',
     'tl': _tl(round(_e13 + 2.0, 2), False, _join([[0.0, 'on', '켜기', 1, 0], [0.3, 'fade', 'A 만', 1, 0]], _L13,
                                                [[round(_e13 + 1.0, 2), 'fade', 'FADE 로 돌아감', 1, 0]]))},
    {'name': '하이라이트 - 교차 사이 짧은 교대', 'look': SNAP, 'wiring': '초록 L2 (최종)', 'role': 'highlight',
     'desc': '서서히 교차 -> 좌우 교대 0.7초 4초 -> 서서히 교차 -> 좌우 교대 4초 -> FADE. 매끈한 것과 딱딱한 것이 번갈아',
     'tl': _tl(round(_e14b + 2.0, 2), False, _join([[0.0, 'on', '켜기', 1, 0], [0.3, 'fade', '서서히 교차', 1, 0]], _L14a,
                                                 [[round(_e14a + 1.0, 2), 'fade', '서서히 교차', 1, 0]], _L14b,
                                                 [[round(_e14b + 1.0, 2), 'fade', 'FADE 로 돌아감', 1, 0]]))},
]


def default_timelines():
    """처음 실행할 때 넣어 두는 초안: 앰비언트 = FADE 그대로, 하이라이트 = 빠른 교차 세 번 (초록 L2 배선, 11/25 저녁 카메라 판정 끊김 0).
    넷째 판은 양쪽 멈춤(W) 에서 모드가 바뀌며 깜빡여 뺐다. 위 PRESETS 설명 참고."""
    pick = {p['name']: p['tl'] for p in PRESETS}
    return {'ambient': json.loads(json.dumps(pick['고요 - A 만 켜 둠 (움직임 없음)'])),
            'highlight': json.loads(json.dumps(pick['하이라이트 - 영상 맞춤 65초 (ver1)']))}


def clean_timeline(tl, valid_keys):
    """파일에서 읽은 타임라인 하나를 쓸 수 있는 모양으로 다듬는다. 모르는 동작이나 깨진 줄은 버린다."""
    steps = []
    for row in tl.get('steps', []) if isinstance(tl, dict) else []:
        try:
            t, key = float(row[0]), str(row[1])
            note = str(row[2]) if len(row) > 2 else ''
            count = max(1, min(60, int(row[3]))) if len(row) > 3 else 1
            span = max(0.0, float(row[4])) if len(row) > 4 else 0.0
        except (TypeError, ValueError, IndexError):
            continue
        if key in valid_keys and t >= 0:
            steps.append([round(t, 2), key, note, count, round(span if count > 1 else 0.0, 2)])
    steps.sort(key=lambda r: r[0])
    try:
        length = float(tl.get('length', 0))
    except (TypeError, ValueError, AttributeError):
        length = 0.0
    last = max([r[0] + r[4] for r in steps] or [0.0])
    length = max(length, last + 0.5, 1.0)
    out = {'length': round(length, 2), 'loop': bool(tl.get('loop', False)) if isinstance(tl, dict) else False, 'steps': steps}
    if isinstance(tl, dict):
        out.update(extras(tl))
    return out


EXTRA_KEYS = ('video', 'video_at', 'now')   # 영상 파일, 영상 시작 시각, 누르면 기다리지 않고 바로 시작


def extras(tl):
    out = {}
    if isinstance(tl.get('video'), str) and tl['video']:
        out['video'] = tl['video']
        try:
            out['video_at'] = max(0.0, float(tl.get('video_at', 0.0)))
        except (TypeError, ValueError):
            out['video_at'] = 0.0
    if tl.get('now'):
        out['now'] = True
    return out


def video_path(tl):
    """타임라인에 딸린 영상 파일의 전체 경로 (없으면 None)."""
    v = tl.get('video') if isinstance(tl, dict) else None
    if not v:
        return None
    return v if os.path.isabs(v) else os.path.join(HERE, v)


def load_timelines(valid_keys, path=None):
    path = path or TIMELINES_PATH
    base = default_timelines()
    if os.path.exists(path):
        try:
            with open(path, encoding='utf-8') as f:
                raw = json.load(f)
            for k in TL_KEYS:
                if isinstance(raw.get(k), dict):
                    base[k] = raw[k]
        except (OSError, ValueError):
            pass
    return {k: clean_timeline(base[k], valid_keys) for k in TL_KEYS}


def save_timelines(tls, path=None):
    with open(path or TIMELINES_PATH, 'w', encoding='utf-8') as f:
        json.dump({k: tls[k] for k in TL_KEYS}, f, ensure_ascii=False, indent=1)


def expand(tl):
    """줄마다 횟수만큼 풀어서 [시각, 버튼, 메모, 그 줄의 첫 번째인지, 횟수] 목록으로 만든다 (시각 순)."""
    out = []
    for row in tl['steps']:
        t, key, note = row[0], row[1], row[2] if len(row) > 2 else ''
        count = row[3] if len(row) > 3 else 1
        span = row[4] if len(row) > 4 else 0.0
        for i in range(count):
            when = t + (span * i / (count - 1) if count > 1 else 0.0)
            out.append([round(when, 3), key, note if i == 0 else '', i == 0, count])
    out.sort(key=lambda r: r[0])
    return out


class TimelinePlayer:
    """타임라인 재생기.

    send(key) : 동작 하나를 보드로 보내는 함수. 보냈으면 True.
    clock()   : 지금 시각(초). 계속 커지기만 하면 된다.
    tick() 을 자주(화면에서는 0.02초마다) 불러 주면 때가 된 줄을 차례로 보낸다.
    """

    def __init__(self, send, clock):
        self.send, self.clock = send, clock
        self.timelines = {}
        self.current = None             # 지금 도는 타임라인 이름
        self.after = None               # 끝나면 이어서 틀 타임라인 이름
        self.t0 = 0.0
        self.index = 0
        self.last_send = -1e9
        self.sent = 0
        self.flat = []
        self.last_fade = None           # 마지막으로 FADE 를 보낸 시각 (점멸기 FADE 가 어디쯤 도는지 알려고)
        self.static = None              # FADE 뒤에 보낸 정지 상태 버튼
        self.pending = None             # 'A 만' 이 될 때까지 기다리는 (타임라인, 이어서 틀 것)

    def play(self, key, after=None):
        self.pending = None
        self.current, self.after = key, after
        self.t0 = self.clock()
        self.index = 0
        self.flat = expand(self.timelines[key])

    def wait_left(self):
        """지금 FADE 를 새로 걸면 B 가 툭 꺼지는지. 꺼진다면 'A 만' 이 될 때까지 남은 초, 아니면 0.
        FADE 는 늘 'A 만' 부터 다시 돌기 때문에 B 가 켜져 있는 3~18초 구간에 걸면 B 가 툭 꺼짐 (11/25 저녁 실측)."""
        if self.last_fade is None or self.static is not None:
            return 0.0
        p = self.clock() - self.last_fade
        if 2.4 <= p < CROSS_MIN - 0.3:
            return CROSS_MIN - 0.3 - p
        return 0.0

    def play_smooth(self, key, after=None):
        """도는 중이면 B 가 다 꺼진 'A 만' 일 때 넘어가도록 기다렸다가 튼다 (최대 약 16초). 그 사이 지금 것은 계속 돎.
        'now' 가 붙은 타임라인(영상 맞춤 하이라이트)은 기다리지 않고 바로 시작 - 스스로 어둡게 끊고 들어감."""
        if self.current and self.wait_left() > 0 and not self.timelines[key].get('now'):
            self.pending = (key, after)
        else:
            self.play(key, after)

    def stop(self):
        self.current = self.after = self.pending = None

    def position(self):
        return (self.clock() - self.t0) if self.current else 0.0

    def tick(self):
        """때가 된 줄을 최대 한 개 보낸다. 방금 보낸 (타임라인 이름, 줄) 을 돌려주고, 없으면 None."""
        if not self.current:
            return None
        if self.pending and self.wait_left() <= 0:
            self.play(*self.pending)
        tl = self.timelines[self.current]
        now = self.clock()
        pos = now - self.t0
        steps = self.flat
        if self.index < len(steps) and steps[self.index][0] <= pos:
            if now - self.last_send < MIN_GAP:
                return None
            step = steps[self.index]
            self.index += 1
            self.last_send = now
            if self.send(step[1]):
                self.sent += 1
                if step[1] in ('fade', 'smooth'):
                    self.last_fade, self.static = now, None
                elif step[1] not in ('on', 'off', 'bright_up', 'bright_down'):
                    self.static = step[1]
            return (self.current, step)
        if self.index >= len(steps) and pos >= tl['length']:
            if self.after:
                self.play(self.after)
            elif tl['loop']:
                self.play(self.current)
            else:
                self.stop()
        return None
