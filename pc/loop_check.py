# -*- coding: utf-8 -*-
"""보드 안에서 송신 전구 -> 수신 부품으로 신호가 넘어가는지 확인 (점멸기 없이).

실행: python loop_check.py COM29
송신 전구 머리와 수신 부품 머리를 서로 마주 보게 가까이 둔 상태에서 돌린다.
"""
import sys
import time

import serial

import ir_bridge_app as A

port = sys.argv[1] if len(sys.argv) > 1 else 'COM29'
codes = [0xF7C03F, 0xF740BF, 0xF720DF, 0xF7A05F, 0xF7E01F]
s = serial.Serial(port, 115200, timeout=0.2)
time.sleep(2.0)
s.read(4096)
ok = 0
for want in codes:
    s.write(('LOOP %X\n' % want).encode('ascii'))
    t = time.time()
    buf = b''
    level = ''
    got = None
    while time.time() - t < 2.5:
        buf += s.read(4096)
        while b'\n' in buf:
            line, buf = buf.split(b'\n', 1)
            text = line.decode('ascii', 'replace').strip()
            if text.startswith('OK LOOP'):
                level = text[8:]
            elif text.startswith('IR '):
                code = A.tidy_code(A.parse_ir_line(text) or {})
                if code.get('type', -1) > 0:
                    got = int(code['value'], 16)
                elif got is None:
                    got = -1
    if got == want:
        ok += 1
        result = '같은 값으로 읽힘'
    elif got is None:
        result = '아무것도 안 읽힘'
    elif got == -1:
        result = '뭔가 읽혔지만 값으로 못 풂'
    else:
        result = '다른 값으로 읽힘 %X' % got
    print('보냄 %06X  %-22s  수신 핀: %s' % (want, result, level))
s.close()
print('결과: %d / %d' % (ok, len(codes)))
