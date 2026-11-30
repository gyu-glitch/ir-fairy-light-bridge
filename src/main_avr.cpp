// 리모컨 신호 중계기 - 아두이노 우노 / 나노용
//   PC 가 USB(시리얼 115200)로 한 줄씩 명령을 보내면 적외선으로 리모컨 신호를 내보낸다.
//   수신 모듈에 리모컨을 대고 누르면 그 신호를 읽어 PC 로 알려 준다(신호 배우기).
//   명령 형식은 ESP32 용(main.cpp)과 같아서 PC 앱(pc\ir_bridge_app.py)을 그대로 쓴다.
//
// 핀
//   3 : 적외선 송신 모듈 신호 (이 보드에서는 3번으로 고정)
//   2 : 적외선 수신 모듈 신호
//   4~9 : PULSE 명령으로 쓸 수 있는 핀
//
// PC -> 보드 (한 줄, 끝은 줄바꿈)
//   ID                               -> OK IRBRIDGE 1
//   SEND <종류번호> <16진값> <비트수> [반복]   16진값 = 주소 4자리 + 명령 4자리
//   RAW <kHz> <마이크로초,마이크로초,...>    읽은 그대로 다시 보내기
//   PULSE <핀> <밀리초>
// 보드 -> PC
//   IR <종류번호> <종류이름> <16진값> <비트수> RAW <kHz> <마이크로초,...>
//   OK ... / ERR ...
#include <Arduino.h>

#define RAW_BUFFER_LENGTH 200
#define IR_SEND_PIN 3
#define IR_RECV_PIN 2
#include <IRremote.hpp>

static const uint8_t kPulsePins[] = {4, 5, 6, 7, 8, 9};
static const uint8_t kMaxRaw = 200;
static uint16_t rawBuf[kMaxRaw];

// 보드 기억 공간이 작아서 한 줄을 통째로 담지 않고, 들어오는 대로 낱말 단위로 푼다
enum Cmd : uint8_t { C_NONE, C_ID, C_SEND, C_RAW, C_PULSE, C_BAD };
static Cmd cmd = C_NONE;
static char tok[20];
static uint8_t tlen = 0;
static uint16_t argn = 0;
static uint32_t arg[4];
static uint8_t rawN = 0;
static bool bad = false;

static bool pulsePinAllowed(long pin) {
  for (uint8_t p : kPulsePins) if (p == pin) return true;
  return false;
}

static void endToken() {
  if (!tlen) return;
  tok[tlen] = 0;
  tlen = 0;
  if (cmd == C_NONE) {
    strupr(tok);
    if (!strcmp(tok, "ID")) cmd = C_ID;
    else if (!strcmp(tok, "SEND")) cmd = C_SEND;
    else if (!strcmp(tok, "RAW")) cmd = C_RAW;
    else if (!strcmp(tok, "PULSE")) cmd = C_PULSE;
    else cmd = C_BAD;
    return;
  }
  if (cmd == C_SEND) {
    if (argn < 4) arg[argn] = strtoul(tok, nullptr, argn == 1 ? 16 : 10);
  } else if (cmd == C_PULSE) {
    if (argn < 2) arg[argn] = strtoul(tok, nullptr, 10);
  } else if (cmd == C_RAW) {
    long v = atol(tok);
    if (argn == 0) arg[0] = v;
    else if (v <= 0 || v > 65000 || rawN >= kMaxRaw) bad = true;
    else rawBuf[rawN++] = (uint16_t)v;
  }
  argn++;
}

static void endLine() {
  endToken();
  if (cmd == C_ID) {
    Serial.println(F("OK IRBRIDGE 1"));
  } else if (cmd == C_SEND) {
    long repeat = argn >= 4 ? (long)arg[3] : 0;
    if (argn < 3 || arg[0] == 0 || arg[0] > 60 || repeat < 0 || repeat > 10) {
      Serial.println(F("ERR SEND <type> <hex> <bits> [repeat]"));
    } else {
      IrReceiver.stop();              // 내가 보낸 신호를 내가 다시 읽지 않게
      IrSender.write((decode_type_t)arg[0], (uint16_t)(arg[1] >> 16), (uint16_t)(arg[1] & 0xFFFF), (int_fast8_t)repeat);
      delay(40);
      IrReceiver.start();
      Serial.println(F("OK SEND"));
    }
  } else if (cmd == C_RAW) {
    if (bad || argn < 5 || arg[0] < 30 || arg[0] > 60) {
      Serial.println(F("ERR RAW <khz> <us,us,...>"));
    } else {
      IrReceiver.stop();
      IrSender.sendRaw(rawBuf, rawN, (uint_fast8_t)arg[0]);
      delay(40);
      IrReceiver.start();
      Serial.println(F("OK RAW"));
    }
  } else if (cmd == C_PULSE) {
    if (argn < 2 || !pulsePinAllowed((long)arg[0]) || arg[1] < 10 || arg[1] > 2000) {
      Serial.println(F("ERR range"));
    } else {
      digitalWrite((uint8_t)arg[0], HIGH);
      delay(arg[1]);
      digitalWrite((uint8_t)arg[0], LOW);
      Serial.println(F("OK PULSE"));
    }
  } else if (cmd == C_BAD) {
    Serial.println(F("ERR unknown"));
  }
  cmd = C_NONE;
  argn = 0;
  rawN = 0;
  bad = false;
}

static void reportReceived() {
  IRData &d = IrReceiver.decodedIRData;
  if (d.flags & IRDATA_FLAGS_WAS_OVERFLOW) { Serial.println(F("ERR overflow")); return; }
  // 눌린 채로 있을 때 오는 반복 신호는 알리지 않는다
  if (d.flags & IRDATA_FLAGS_IS_REPEAT) return;
  // 종류를 모르거나 값만으로 다시 만들 수 없는 신호는 종류번호 0 으로 알려서 PC 가 읽은 그대로 보내게 한다
  bool known = d.protocol != UNKNOWN && d.protocol != PULSE_DISTANCE && d.protocol != PULSE_WIDTH;
  Serial.print(F("IR "));
  Serial.print(known ? (int)d.protocol : 0);
  Serial.print(' ');
  Serial.print(getProtocolString(d.protocol));
  Serial.print(' ');
  Serial.print(((uint32_t)d.address << 16) | d.command, HEX);
  Serial.print(' ');
  Serial.print(d.numberOfBits);
  Serial.print(F(" RAW 38 "));
  // rawbuf[0] 은 신호 앞의 빈 구간이라 뺀다
  for (uint16_t i = 1; i < IrReceiver.irparams.rawlen; i++) {
    if (i > 1) Serial.print(',');
    Serial.print((uint32_t)IrReceiver.irparams.rawbuf[i] * MICROS_PER_TICK);
  }
  Serial.println();
}

void setup() {
  Serial.begin(115200);
  for (uint8_t p : kPulsePins) { pinMode(p, OUTPUT); digitalWrite(p, LOW); }
  IrSender.begin();
  IrReceiver.begin(IR_RECV_PIN, DISABLE_LED_FEEDBACK);
  Serial.println(F("OK IRBRIDGE 1"));
}

void loop() {
  while (Serial.available()) {
    char ch = (char)Serial.read();
    if (ch == '\n' || ch == '\r') {
      endLine();
    } else if (ch == ' ' || ch == ',') {
      endToken();
    } else if (tlen < sizeof(tok) - 1) {
      tok[tlen++] = ch;
    }
  }
  if (IrReceiver.decode()) {
    reportReceived();
    IrReceiver.resume();
  }
}
