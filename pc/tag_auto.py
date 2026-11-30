# -*- coding: utf-8 -*-
"""폼포 태그 받기 - 푸빌라 손 브리지(hand_bridge.py, ws 8767)에 붙어 태그 올림을 알려 줌.

브리지가 보내는 것 (puuvilla-hand-bridge\\README.md):
  {"type":"tag_on","epc":"...","rssi":-41}   태그 올림 (다른 태그로 바뀌어도 다시 옴)
  {"type":"tag_off","epc":"..."}             태그 내림
  {"type":"status", ... "tag":{"present":..}} 2초마다
끊기면 3초마다 다시 붙음.
"""
import json

from PySide6 import QtCore

try:
    from PySide6 import QtWebSockets
except ImportError:                     # PySide6_Addons 가 없으면 자동 재생 못 씀
    QtWebSockets = None


class TagListener(QtCore.QObject):
    tagOn = QtCore.Signal(str, object)          # epc, rssi (없으면 None)
    tagOff = QtCore.Signal(str)
    linkChanged = QtCore.Signal(bool, str)      # 붙었는지, 설명

    def __init__(self, parent=None):
        super().__init__(parent)
        self.url = ''
        self.ok = False
        self.ws = None
        self.retry = QtCore.QTimer(self)
        self.retry.setInterval(3000)
        self.retry.timeout.connect(self._open)
        if QtWebSockets:
            self.ws = QtWebSockets.QWebSocket()
            self.ws.setParent(self)
            self.ws.connected.connect(self._on_open)
            self.ws.disconnected.connect(self._on_close)
            self.ws.textMessageReceived.connect(self._on_text)

    def start(self, url):
        if not self.ws:
            self.linkChanged.emit(False, 'PySide6_Addons 없음 - 태그를 받을 수 없음')
            return
        self.url = url.strip()
        self.ws.abort()
        self.retry.start()
        self._open()

    def stop(self):
        self.retry.stop()
        if self.ws:
            self.ws.abort()
        self._set(False, '꺼짐')

    def _open(self):
        if self.ws and self.url and not self.ok:
            self.ws.abort()
            self.ws.open(QtCore.QUrl(self.url))

    def _set(self, ok, text):
        self.ok = ok
        self.linkChanged.emit(ok, text)

    def _on_open(self):
        self._set(True, '브리지 연결됨')

    def _on_close(self):
        if self.ok or self.retry.isActive():
            self._set(False, '브리지 연결 안 됨 (3초마다 다시 시도)')

    def _on_text(self, text):
        try:
            ev = json.loads(text)
        except ValueError:
            return
        kind = ev.get('type')
        if kind == 'tag_on' and ev.get('epc'):
            self.tagOn.emit(str(ev['epc']), ev.get('rssi'))
        elif kind == 'tag_off':
            self.tagOff.emit(str(ev.get('epc') or ''))
