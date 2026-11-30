# -*- coding: utf-8 -*-
"""타임라인 편집 부품 — 효과 막대 한 줄, 효과 넣기 단추, 조명 예상 그림, 고른 막대 조절 칸.

효과 막대 = 버튼 하나를 누른 때부터 다음 버튼까지.
  - 효과 단추를 막대 위에 끌어 놓으면 그 막대의 효과가 바뀜. 단추를 누르면 재생 위치에 새 막대.
  - 막대를 끌면 시작 시각이 옮겨짐. 두 번 누르면 그 자리에서 나눔. Delete 로 지움.
  - 막대 안의 옅은 선 = 그 구간 줄조명 전체 밝기 예상 (timeline.simulate, 점멸기 실측 성질).
  - 막대 머리의 빨간 점 = 툭 어두워짐, 노란 점 = 한 프레임 껌뻑일 수 있음.
"""
import math

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt, QPointF, QRectF

import timeline as TL

MIME = 'application/x-ir-fx'
FX = [  # (버튼, 이름, 색, 설명)
    ('fade', '서서히 교차', '#a0703a', 'A 만 -> 3초 뒤 B 서서히 차오름(가득) -> A 서서히 가라앉음 -> B 만 -> A 서서히 차오름(가득) -> B 서서히 가라앉음 -> A 만'),
    ('both', '양쪽 가득', '#c48a22', '두 묶음 다 바로 켬 (확 켜짐). 빠져나갈 때 다음 효과에 따라 툭 꺼질 수 있음'),
    ('l1', 'A 만', '#b5513f', 'A 묶음만 켬 (반 밝기)'),
    ('l2', 'B 만', '#3f8f60', 'B 묶음만 켬 (반 밝기)'),
    ('on', '켜기', '#5a5a5a', '꺼져 있을 때 켬 (꺼지기 전 상태로). 켜져 있으면 변화 없음'),
    ('off', '끔', '#3a3a3a', '전부 바로 끔'),
]
FX_NAME = {k: n for k, n, c, d in FX}
FX_COL = {k: c for k, n, c, d in FX}
FX_DESC = {k: d for k, n, c, d in FX}
HEAD_W = 0
RULER_H = 30
TRACK_H = 62


def phases(key, t0, t1, video_at):
    """막대 하나가 하는 일을 영상 기준 시각으로 풀어 씀 -> [(시작, 끝, 설명)]."""
    if key != 'fade':
        return [(t0 - video_at, t1 - video_at, FX_NAME.get(key, key))]
    segs = [(0, 3, 'A 만 (반)'), (3, 5.5, 'B 서서히 차오름 -> 가득'), (5.5, 5.8, '가득'), (5.8, 8, 'A 서서히 가라앉음'),
            (8, 13, 'B 만 (반)'), (13, 15.2, 'A 서서히 차오름 -> 가득'), (15.2, 16, '가득'), (16, 17.8, 'B 서서히 가라앉음'),
            (17.8, 30.3, 'A 만 (반)')]
    out, base = [], t0
    while base < t1 - 1e-6:
        for a, b, text in segs:
            s, e = base + a, min(base + b, t1)
            if s >= t1 - 1e-6:
                break
            out.append((s - video_at, e - video_at, text))
        base += 30.3
    return out


class PaletteButton(QtWidgets.QPushButton):
    """효과 단추: 누르면 재생 위치에 넣기, 끌면 막대 위에 놓아 바꾸기."""
    insert = QtCore.Signal(str)

    def __init__(self, key, parent=None):
        super().__init__(FX_NAME[key], parent)
        self.key = key
        self._press = None
        col = QtGui.QColor(FX_COL[key])
        self.setStyleSheet('QPushButton{background:%s;color:white;border:1px solid #111;font-weight:bold;padding:5px 12px;}'
                           'QPushButton:hover{background:%s;}' % (col.name(), col.lighter(125).name()))
        self.setToolTip('%s\n\n누르기: 재생 위치에 새 막대로 넣기\n끌어서 막대 위에 놓기: 그 막대를 이 효과로 바꾸기' % FX_DESC[key])
        self.clicked.connect(lambda: self.insert.emit(self.key))

    def mousePressEvent(self, e):
        self._press = e.position()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._press is not None and (e.position() - self._press).manhattanLength() > 8:
            self._press = None
            self.setDown(False)
            drag = QtGui.QDrag(self)
            mime = QtCore.QMimeData()
            mime.setData(MIME, self.key.encode())
            drag.setMimeData(mime)
            pm = QtGui.QPixmap(self.size())
            self.render(pm)
            drag.setPixmap(pm)
            drag.setHotSpot(QtCore.QPoint(pm.width() // 2, pm.height() // 2))
            drag.exec(Qt.CopyAction)
            return
        super().mouseMoveEvent(e)


class EffectTrack(QtWidgets.QWidget):
    """눈금 + 효과 막대 한 줄."""
    willEdit = QtCore.Signal()          # 고치기 직전 (되돌리기용)
    edited = QtCore.Signal()
    seek = QtCore.Signal(float)
    selected = QtCore.Signal(object)
    viewChanged = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.tl = None
        self.video_at = 0.0
        self.scenes = []
        self.sim = None
        self.sel = None
        self.drag = None
        self.drop_at = None
        self.playhead = 0.0
        self.pps = None
        self.sx = 0.0
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumHeight(RULER_H + TRACK_H + 14)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)

    # ---- 자료
    def set_timeline(self, tl, keep=None):
        self.tl = tl
        self.video_at = tl.get('video_at', 0.0) if tl.get('video') else 0.0
        self.scenes = TL.VIDEO_SCENES if tl.get('video') else []
        if keep is not None:
            self.sel = next((i for i, r in enumerate(tl['steps']) if abs(r[0] - keep[0]) < 1e-6 and r[1] == keep[1]), None)
        elif self.sel is not None and self.sel >= len(tl['steps']):
            self.sel = None
        self.sim = TL.simulate(tl)
        self.selected.emit(self.sel)
        self.viewChanged.emit()
        self.update()

    def sel_row(self):
        return self.tl['steps'][self.sel] if (self.tl and self.sel is not None and self.sel < len(self.tl['steps'])) else None

    def select(self, i):
        self.sel = i
        self.selected.emit(i)
        self.update()

    # ---- 자리
    def length(self):
        return self.tl['length'] if self.tl else 60.0

    def fit_pps(self):
        return (self.width() - 24) / max(1.0, self.length())

    def scale(self):
        return self.pps or self.fit_pps()

    def t2x(self, t):
        return 12 + t * self.scale() - self.sx

    def x2t(self, x):
        return (x - 12 + self.sx) / self.scale()

    def content_w(self):
        return self.length() * self.scale() + 24

    def set_zoom(self, pps):
        c = self.x2t(self.width() / 2)
        self.pps = None if pps is None or pps <= self.fit_pps() * 1.001 else pps
        self.sx = 0.0 if self.pps is None else max(0.0, c * self.pps - self.width() / 2 + 12)
        self.clamp()
        self.viewChanged.emit()
        self.update()

    def clamp(self):
        self.sx = max(0.0, min(self.sx, max(0.0, self.content_w() - self.width())))

    def follow(self, t):
        if self.pps:
            x = self.t2x(t)
            if x < 20 or x > self.width() - 20:
                self.sx = max(0.0, t * self.pps - self.width() * 0.2)
                self.clamp()
                self.viewChanged.emit()

    def blocks(self):
        if not self.tl:
            return []
        st = self.tl['steps']
        order = sorted(range(len(st)), key=lambda i: st[i][0])
        return [(i, st[i][0], st[order[j + 1]][0] if j + 1 < len(order) else self.length(), st[i][1]) for j, i in enumerate(order)]

    def bar_rect(self, t0, t1):
        return QRectF(self.t2x(t0), RULER_H + 6, max(4.0, self.t2x(t1) - self.t2x(t0) - 2), TRACK_H - 6)

    def bar_at(self, x, y):
        if y < RULER_H:
            return None
        for i, t0, t1, k in self.blocks():
            if self.t2x(t0) - 2 <= x < self.t2x(t1):
                return i
        return None

    # ---- 그리기
    def paintEvent(self, ev):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing, True)
        W, H = self.width(), self.height()
        p.fillRect(self.rect(), QtGui.QColor('#1b1b1b'))
        if not self.tl:
            p.end()
            return
        L, sc = self.length(), self.scale()
        f = p.font()
        f.setPointSizeF(8.5)
        p.setFont(f)
        fm = p.fontMetrics()
        step = next((s for s in (0.5, 1, 2, 5, 10, 15, 30, 60) if s * sc >= 56), 120)

        # 눈금 (영상 기준 초) + 장면 이름
        p.fillRect(QRectF(0, 0, W, RULER_H), QtGui.QColor('#262626'))
        t = -math.floor(self.video_at / step) * step if self.video_at else 0.0
        while t + self.video_at <= L + 1e-6:
            x = round(self.t2x(t + self.video_at)) + 0.5
            if x >= 0:
                p.setPen(QtGui.QColor('#5c5c5c'))
                p.drawLine(QPointF(x, RULER_H - 9), QPointF(x, RULER_H))
                for k in range(1, 5):
                    xm = x + step * sc * k / 5
                    p.drawLine(QPointF(xm, RULER_H - 4), QPointF(xm, RULER_H))
                p.setPen(QtGui.QColor('#9a9a9a'))
                p.drawText(QPointF(x + 3, 12), '%g' % t)
            t = round(t + step, 6)
        for k, (st, name) in enumerate(self.scenes):
            x = self.t2x(self.video_at + st)
            nx = self.t2x(self.video_at + (self.scenes[k + 1][0] if k + 1 < len(self.scenes) else TL.VIDEO_LEN))
            p.setPen(QtGui.QPen(QtGui.QColor('#4f7aa6'), 1))
            p.drawLine(QPointF(x, 15), QPointF(x, RULER_H))
            p.setPen(QtGui.QColor('#8fb3d9'))
            p.drawText(QRectF(x + 3, 14, max(0.0, nx - x - 5), RULER_H - 15), Qt.AlignVCenter | Qt.AlignLeft,
                       fm.elidedText(name, Qt.ElideRight, int(max(0, nx - x - 5))))
        p.fillRect(QRectF(0, RULER_H - 1, W, 1), QtGui.QColor('#0e0e0e'))

        # 영상 밖 구간
        if self.tl.get('video'):
            for a0, a1 in ((0.0, self.video_at), (self.video_at + TL.VIDEO_LEN, L)):
                if a1 > a0:
                    p.fillRect(QRectF(self.t2x(a0), RULER_H, self.t2x(a1) - self.t2x(a0), H - RULER_H), QtGui.QColor('#151515'))

        # 막대
        tt, aa, bb, flags = self.sim
        tot = (aa + bb) / 2.0
        for i, t0, t1, key in self.blocks():
            r = self.bar_rect(t0, t1)
            sel = i == self.sel
            col = QtGui.QColor(FX_COL.get(key, '#666'))
            if self.drop_at == i:
                col = col.lighter(150)
            path = QtGui.QPainterPath()
            path.addRoundedRect(r, 4, 4)
            p.fillPath(path, col.lighter(118) if sel else col)
            # 그 구간 밝기 예상 (아래 = 꺼짐, 위 = 가득)
            p.save()
            p.setClipPath(path)
            x0, x1 = int(max(r.left(), 0)), int(min(r.right(), W))
            if x1 > x0:
                xs = np.arange(x0, x1, 2)
                k = np.clip((self.x2t(xs) / TL.SIM_DT).astype(int), 0, len(tot) - 1)
                ys = r.bottom() - 4 - tot[k] * (r.height() - 22)
                area = QtGui.QPainterPath()
                area.moveTo(x0, r.bottom())
                for x, y in zip(xs, ys):
                    area.lineTo(float(x), float(y))
                area.lineTo(float(xs[-1]), r.bottom())
                area.closeSubpath()
                p.fillPath(area, QtGui.QColor(255, 220, 150, 55))
                line = QtGui.QPainterPath()
                for j, (x, y) in enumerate(zip(xs, ys)):
                    (line.lineTo if j else line.moveTo)(float(x), float(y))
                p.setPen(QtGui.QPen(QtGui.QColor(255, 236, 200, 170), 1.3))
                p.drawPath(line)
            p.restore()
            p.setPen(QtGui.QPen(QtGui.QColor('#ffffff') if sel else col.darker(170), 2 if sel else 1))
            p.drawPath(path)
            if r.width() > 34:
                p.setPen(QtGui.QColor('#ffffff'))
                fb = p.font()
                fb.setBold(True)
                p.setFont(fb)
                label = FX_NAME.get(key, key)
                p.drawText(QRectF(r.left() + 7, r.top() + 2, r.width() - 10, 16), Qt.AlignVCenter | Qt.AlignLeft,
                           p.fontMetrics().elidedText(label, Qt.ElideRight, int(r.width() - 12)))
                fb.setBold(False)
                p.setFont(fb)
        # 경고 점
        for tf, kind, text in flags:
            x = self.t2x(tf)
            p.setPen(QtGui.QPen(QtGui.QColor('#111'), 1))
            p.setBrush(QtGui.QColor('#ff4a4a' if kind == 'drop' else '#e8c23a'))
            p.drawEllipse(QPointF(x + 1, RULER_H + 3), 4.5, 4.5)
            p.setBrush(Qt.NoBrush)

        # 재생 위치
        x = round(self.t2x(self.playhead)) + 0.5
        p.setPen(QtGui.QPen(QtGui.QColor('#f0b040'), 1.6))
        p.drawLine(QPointF(x, 8), QPointF(x, H))
        p.setBrush(QtGui.QColor('#f0b040'))
        p.setPen(Qt.NoPen)
        p.drawPolygon([QPointF(x - 6, 0), QPointF(x + 6, 0), QPointF(x + 6, 7), QPointF(x, 13), QPointF(x - 6, 7)])
        p.setBrush(Qt.NoBrush)
        if self.hasFocus():
            p.setPen(QtGui.QPen(QtGui.QColor(45, 140, 235, 110), 1))
            p.drawRect(QRectF(0.5, 0.5, W - 1, H - 1))
        p.end()

    # ---- 마우스·키
    def mousePressEvent(self, e):
        self.setFocus()
        pos = e.position()
        if not self.tl:
            return
        if e.button() == Qt.RightButton:
            self.menu(pos, e.globalPosition().toPoint())
            return
        i = self.bar_at(pos.x(), pos.y())
        if pos.y() < RULER_H or i is None:
            self.drag = 'seek'
            self._seek(pos.x())
            return
        self.select(i)
        self.drag = [i, pos.x(), self.tl['steps'][i][0], False]

    def _seek(self, x):
        self.playhead = max(0.0, min(self.length(), self.x2t(x)))
        self.seek.emit(self.playhead)
        self.update()

    def mouseMoveEvent(self, e):
        pos = e.position()
        if self.drag == 'seek':
            self._seek(pos.x())
            return
        if isinstance(self.drag, list):
            i, x0, t0, moved = self.drag
            if not moved and abs(pos.x() - x0) < 4:
                return
            if not moved:
                self.willEdit.emit()
                self.drag[3] = True
            t = round(max(0.0, min(self.length() - 0.1, t0 + (pos.x() - x0) / self.scale())) * 20) / 20.0
            self.tl['steps'][i][0] = t
            self.sim = TL.simulate(self.tl)
            self.selected.emit(i)
            QtWidgets.QToolTip.showText(e.globalPosition().toPoint(), '영상 %.2f초부터' % (t - self.video_at), self)
            self.update()
            return
        i = self.bar_at(pos.x(), pos.y())
        self.setCursor(Qt.OpenHandCursor if i is not None else Qt.ArrowCursor)
        near = [f for f in (self.sim[3] if self.sim else []) if abs(self.t2x(f[0]) - pos.x()) < 6 and pos.y() < RULER_H + 12]
        if near:
            QtWidgets.QToolTip.showText(e.globalPosition().toPoint(), near[0][2], self)

    def mouseReleaseEvent(self, e):
        if isinstance(self.drag, list) and self.drag[3]:
            self.edited.emit()
        self.drag = None

    def mouseDoubleClickEvent(self, e):
        i = self.bar_at(e.position().x(), e.position().y())
        if i is not None:
            self.split(self.x2t(e.position().x()), i)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Delete, Qt.Key_Backspace) and self.sel is not None:
            self.delete(self.sel)
        else:
            super().keyPressEvent(e)

    def wheelEvent(self, e):
        d = e.angleDelta().y() or e.angleDelta().x()
        if e.modifiers() & Qt.ControlModifier:
            self.set_zoom(self.scale() * (1.2 if d > 0 else 1 / 1.2))
        elif self.pps:
            self.sx -= d
            self.clamp()
            self.viewChanged.emit()
            self.update()

    def menu(self, pos, gpos):
        t = round(max(0.0, self.x2t(pos.x())) * 20) / 20.0
        i = self.bar_at(pos.x(), pos.y())
        m = QtWidgets.QMenu(self)
        if i is not None:
            ch = m.addMenu('효과 바꾸기')
            for k, n, c, d in FX:
                ch.addAction(n, lambda k=k: self.change(i, k))
            m.addAction('여기서 나누기 (두 번 누르기)', lambda: self.split(t, i))
            m.addAction('지우기 (Delete)', lambda: self.delete(i))
            m.addSeparator()
        add = m.addMenu('여기(영상 %.1f초)에 새 막대' % (t - self.video_at))
        for k, n, c, d in FX:
            add.addAction(n, lambda k=k: self.insert(t, k))
        m.exec(gpos)

    # ---- 끌어 놓기
    def dragEnterEvent(self, e):
        if e.mimeData().hasFormat(MIME):
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if e.mimeData().hasFormat(MIME):
            self.drop_at = self.bar_at(e.position().x(), max(RULER_H + 1, e.position().y()))
            e.acceptProposedAction()
            self.update()

    def dragLeaveEvent(self, e):
        self.drop_at = None
        self.update()

    def dropEvent(self, e):
        key = bytes(e.mimeData().data(MIME)).decode()
        i = self.bar_at(e.position().x(), max(RULER_H + 1, e.position().y()))
        self.drop_at = None
        if i is not None:
            self.change(i, key)
        else:
            self.insert(round(max(0.0, self.x2t(e.position().x())) * 20) / 20.0, key)
        e.acceptProposedAction()

    # ---- 고치기
    def insert(self, t, key):
        self.willEdit.emit()
        self.tl['steps'].append([round(t, 2), key, '', 1, 0.0])
        self.sel = len(self.tl['steps']) - 1
        self._changed()

    def change(self, i, key):
        self.willEdit.emit()
        self.tl['steps'][i][1] = key
        self.sel = i
        self._changed()

    def split(self, t, i):
        self.insert(round(t * 20) / 20.0, self.tl['steps'][i][1])

    def delete(self, i):
        self.willEdit.emit()
        del self.tl['steps'][i]
        self.sel = None
        self._changed()

    def set_time(self, i, t):
        self.willEdit.emit()
        self.tl['steps'][i][0] = round(max(0.0, t), 2)
        self._changed()

    def _changed(self):
        self.sim = TL.simulate(self.tl)
        self.edited.emit()
        self.update()


class LampPreview(QtWidgets.QWidget):
    """재생 위치의 줄조명 예상 모습 (A·B 묶음 전구가 번갈아 달린 줄 두 가닥)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.a = self.b = 0.0
        self.setMinimumHeight(84)
        self.setMaximumHeight(110)

    def set_ab(self, a, b):
        if abs(a - self.a) > 1e-3 or abs(b - self.b) > 1e-3:
            self.a, self.b = a, b
            self.update()

    def paintEvent(self, ev):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing, True)
        W, H = self.width(), self.height()
        p.fillRect(self.rect(), QtGui.QColor('#0d0d0d'))
        n = max(12, int(W / 26))
        for row in range(2):
            y0 = H * (0.36 + 0.36 * row)
            pts = []
            for i in range(n):
                x = 16 + i * (W - 32) / (n - 1)
                y = y0 + 7 * math.sin(i * 0.55 + row * 1.7)
                pts.append((x, y))
            p.setPen(QtGui.QPen(QtGui.QColor('#2a2a2a'), 1.2))
            for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
                p.drawLine(QPointF(x1, y1), QPointF(x2, y2))
            for i, (x, y) in enumerate(pts):
                v = self.a if (i + row) % 2 == 0 else self.b
                if v > 0.02:
                    g = QtGui.QRadialGradient(QPointF(x, y), 15)
                    g.setColorAt(0, QtGui.QColor(255, 190, 100, int(150 * v)))
                    g.setColorAt(1, QtGui.QColor(255, 190, 100, 0))
                    p.setBrush(g)
                    p.setPen(Qt.NoPen)
                    p.drawEllipse(QPointF(x, y), 15, 15)
                c = 0.12 + 0.88 * v
                p.setBrush(QtGui.QColor(int(255 * c), int(205 * c), int(130 * c)))
                p.setPen(Qt.NoPen)
                p.drawEllipse(QPointF(x, y), 4.2, 4.2)
        p.setPen(QtGui.QColor('#777'))
        p.drawText(QRectF(8, 2, W - 16, 16), Qt.AlignLeft | Qt.AlignVCenter, '줄조명 예상   A %d%%  ·  B %d%%' % (self.a * 100, self.b * 100))
        p.end()


class Inspector(QtWidgets.QWidget):
    """고른 막대: 효과 바꾸기, 시작 시각, 그 막대가 하는 일."""

    def __init__(self, track, parent=None):
        super().__init__(parent)
        self.track = track
        self.loading = False
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(8)
        self.title = QtWidgets.QLabel('막대를 고르세요')
        self.title.setObjectName('title')
        lay.addWidget(self.title)
        grid = QtWidgets.QGridLayout()
        grid.setSpacing(4)
        self.fx_btns = {}
        for n, (k, name, col, d) in enumerate(FX):
            b = QtWidgets.QPushButton(name)
            b.setCheckable(True)
            b.setToolTip(d)
            qc = QtGui.QColor(col)
            b.setStyleSheet('QPushButton{background:#2f2f2f;border:1px solid #1a1a1a;padding:6px;}'
                            'QPushButton:checked{background:%s;color:white;border:1px solid white;font-weight:bold;}' % qc.name())
            b.clicked.connect(lambda _=False, k=k: self._fx(k))
            grid.addWidget(b, n // 3, n % 3)
            self.fx_btns[k] = b
        lay.addLayout(grid)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(QtWidgets.QLabel('시작'))
        self.start = QtWidgets.QDoubleSpinBox()
        self.start.setRange(-10, 3600)
        self.start.setDecimals(2)
        self.start.setSingleStep(0.1)
        self.start.setSuffix(' 초 (영상 기준)')
        self.start.editingFinished.connect(self._time)
        row.addWidget(self.start, 1)
        self.del_btn = QtWidgets.QPushButton('지우기')
        self.del_btn.clicked.connect(lambda: self.track.sel is not None and self.track.delete(self.track.sel))
        row.addWidget(self.del_btn)
        lay.addLayout(row)
        g = QtWidgets.QLabel('이 막대가 하는 일')
        g.setObjectName('group')
        lay.addWidget(g)
        self.what = QtWidgets.QLabel()
        self.what.setWordWrap(True)
        self.what.setTextFormat(Qt.RichText)
        self.what.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        lay.addWidget(self.what, 1)
        self.warn = QtWidgets.QLabel()
        self.warn.setWordWrap(True)
        lay.addWidget(self.warn)
        track.selected.connect(self.load)
        self.load(None)

    def load(self, i):
        row = self.track.sel_row()
        on = row is not None
        for b in self.fx_btns.values():
            b.setEnabled(on)
        self.start.setEnabled(on)
        self.del_btn.setEnabled(on)
        if not on:
            self.title.setText('막대를 고르세요')
            self.what.setText('<span style="color:#8c8c8c">아래 타임라인에서 막대를 누르면 여기서 효과와 시작 시각을 바꿀 수 있습니다.<br><br>'
                              '· 위 효과 단추를 막대에 끌어 놓으면 효과가 바뀝니다<br>· 단추를 누르면 재생 위치에 새 막대가 생깁니다<br>'
                              '· 막대를 끌면 시작이 옮겨지고, 두 번 누르면 그 자리에서 나뉩니다<br>· 스페이스바: 영상 미리보기 재생·멈춤</span>')
            self.warn.setText('')
            return
        self.loading = True
        for k, b in self.fx_btns.items():
            b.setChecked(k == row[1])
        va = self.track.video_at
        self.start.setValue(row[0] - va)
        self.loading = False
        self.title.setText('%s   ·   영상 %.1f초부터' % (FX_NAME.get(row[1], row[1]), row[0] - va))
        t1 = next((b[2] for b in self.track.blocks() if b[0] == self.track.sel), self.track.length())
        lines = ['<tr><td style="color:#8fb3d9;padding-right:10px">%.1f ~ %.1f초</td><td>%s</td></tr>' % (s, e, t)
                 for s, e, t in phases(row[1], row[0], t1, va)]
        self.what.setText('<table>%s</table>' % ''.join(lines))
        warns = [f for f in self.track.sim[3] if abs(f[0] - row[0]) < 0.06] if self.track.sim else []
        self.warn.setText(''.join('<div style="color:%s">● %s</div>' % ('#ff6a6a' if k == 'drop' else '#e8c23a', t) for _, k, t in warns))

    def _fx(self, k):
        if self.track.sel is not None:
            self.track.change(self.track.sel, k)

    def _time(self):
        if not self.loading and self.track.sel is not None:
            t = self.start.value() + self.track.video_at
            if abs(t - self.track.sel_row()[0]) > 1e-3:
                self.track.set_time(self.track.sel, t)
