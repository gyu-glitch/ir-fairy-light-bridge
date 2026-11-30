# -*- coding: utf-8 -*-
"""앱 창 색·모양 (트리 조명 앱 tree-show 와 같은 어두운 편집기 모양)."""
import os
import tempfile

from PySide6 import QtCore, QtGui
from PySide6.QtCore import Qt

BG = '#161616'
PANEL = '#232323'
PANEL2 = '#2b2b2b'
LINE = '#0e0e0e'
EDGE = '#3a3a3a'
TEXT = '#d6d6d6'
DIM = '#8c8c8c'
ACCENT = '#e0a040'
OK = '#35c46a'
WARN = '#ff7a59'

QSS = '''
* { font-family: "Malgun Gothic", "Segoe UI"; font-size: 9pt; color: %(TEXT)s; }
QWidget { background: %(BG)s; }
QWidget#panel, QTabWidget::pane { background: %(PANEL)s; border: 1px solid %(LINE)s; }
QFrame#card { background: %(PANEL)s; border: 1px solid %(LINE)s; border-radius: 4px; }
QScrollArea, QScrollArea > QWidget > QWidget { background: %(PANEL)s; border: 0; }
QLabel { background: transparent; }
QLabel#dim { color: %(DIM)s; }
QLabel#group { color: %(DIM)s; font-weight: bold; padding-top: 6px; border-bottom: 1px solid %(EDGE)s; }
QLabel#timecode { color: %(ACCENT)s; font-family: Consolas, "Malgun Gothic"; font-size: 15pt; font-weight: bold; }
QLabel#title { font-size: 11pt; font-weight: bold; }
QMenu { background: %(PANEL2)s; border: 1px solid %(LINE)s; padding: 4px; }
QMenu::item { padding: 4px 26px 4px 18px; }
QMenu::item:selected { background: %(ACCENT)s; color: white; }
QMenu::separator { height: 1px; background: %(EDGE)s; margin: 4px 6px; }
QPushButton, QToolButton { background: #353535; border: 1px solid #1a1a1a; border-radius: 3px; padding: 4px 10px; }
QPushButton:hover, QToolButton:hover { background: #404040; }
QPushButton:pressed, QToolButton:pressed { background: #2a2a2a; }
QPushButton:checked { background: %(ACCENT)s; border-color: %(ACCENT)s; color: white; }
QPushButton:disabled { color: #666; }
QPushButton#big { font-weight: bold; font-size: 10pt; padding: 8px 16px; }
QPushButton#go { font-weight: bold; font-size: 10pt; padding: 8px 16px; background: #b8741f; border-color: #b8741f; color: white; }
QPushButton#go:hover { background: #cc8526; }
QPushButton#go:disabled { background: #2a2a2a; color: #666; border-color: #1a1a1a; }
QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox { background: #171717; border: 1px solid #3a3a3a; border-radius: 2px; padding: 3px 5px; selection-background-color: %(ACCENT)s; }
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus { border-color: %(ACCENT)s; }
QComboBox QAbstractItemView { background: %(PANEL2)s; selection-background-color: %(ACCENT)s; border: 1px solid %(LINE)s; }
QComboBox::drop-down { border: 0; width: 16px; }
QCheckBox { spacing: 6px; background: transparent; }
QCheckBox::indicator { width: 13px; height: 13px; border: 1px solid #7a7a7a; border-radius: 2px; background: #171717; }
QCheckBox::indicator:checked { background: %(ACCENT)s; border-color: %(ACCENT)s; image: url(@CHECK@); }
QTabBar::tab { background: #1b1b1b; color: %(DIM)s; padding: 5px 14px; border: 1px solid %(LINE)s; border-bottom: 0; margin-right: 1px; }
QTabBar::tab:selected { background: %(PANEL)s; color: %(TEXT)s; border-top: 2px solid %(ACCENT)s; }
QTableWidget { background: #1b1b1b; alternate-background-color: #202020; gridline-color: #2e2e2e; border: 1px solid %(LINE)s; selection-background-color: #5a4630; }
QHeaderView::section { background: %(PANEL2)s; color: %(DIM)s; border: 0; border-right: 1px solid %(LINE)s; border-bottom: 1px solid %(LINE)s; padding: 4px 6px; }
QScrollBar:horizontal { height: 12px; background: #1a1a1a; }
QScrollBar:vertical { width: 12px; background: #1a1a1a; }
QScrollBar::handle { background: #4a4a4a; border-radius: 4px; margin: 2px; min-width: 24px; min-height: 24px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QSplitter::handle { background: %(LINE)s; }
QSplitter::handle:horizontal { width: 4px; }
QSplitter::handle:vertical { height: 4px; }
QToolTip { background: #111; color: %(TEXT)s; border: 1px solid %(EDGE)s; }
''' % dict(BG=BG, PANEL=PANEL, PANEL2=PANEL2, LINE=LINE, EDGE=EDGE, TEXT=TEXT, DIM=DIM, ACCENT=ACCENT, OK=OK)


def apply_style(app):
    app.setStyle('Fusion')
    pal = QtGui.QPalette()
    for role, col in ((QtGui.QPalette.Window, BG), (QtGui.QPalette.Base, '#171717'), (QtGui.QPalette.AlternateBase, '#202020'),
                      (QtGui.QPalette.Button, '#353535'), (QtGui.QPalette.Text, TEXT), (QtGui.QPalette.WindowText, TEXT),
                      (QtGui.QPalette.ButtonText, TEXT), (QtGui.QPalette.Highlight, ACCENT), (QtGui.QPalette.HighlightedText, '#ffffff'),
                      (QtGui.QPalette.ToolTipBase, '#111111'), (QtGui.QPalette.ToolTipText, TEXT), (QtGui.QPalette.PlaceholderText, DIM)):
        pal.setColor(role, QtGui.QColor(col))
    app.setPalette(pal)
    app.setStyleSheet(QSS.replace('@CHECK@', _check_image()))


def _check_image():
    path = os.path.join(tempfile.gettempdir(), 'irbridge_check.png')
    pm = QtGui.QPixmap(26, 26)
    pm.fill(Qt.transparent)
    p = QtGui.QPainter(pm)
    p.setRenderHint(QtGui.QPainter.Antialiasing, True)
    p.setPen(QtGui.QPen(QtGui.QColor('#ffffff'), 4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPolyline([QtCore.QPointF(5, 13.5), QtCore.QPointF(11, 19.5), QtCore.QPointF(21, 7)])
    p.end()
    pm.save(path)
    return path.replace(os.sep, '/')
