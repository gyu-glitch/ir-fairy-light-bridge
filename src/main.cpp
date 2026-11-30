// 리모컨 신호 중계기
//   PC 가 USB(시리얼 115200)로 한 줄씩 명령을 보내면 적외선으로 리모컨 신호를 내보낸다.
//   수신 모듈에 리모컨을 대고 누르면 그 신호를 읽어 PC 로 알려 준다(신호 배우기).
//
// 핀 (platformio.ini 의 build_flags 로 바꿀 수 있음)
//   IR_SEND_PIN  : 적외선 송신 모듈 신호 (점멸기 1번)
//   IR_SEND2_PIN : 적외선 송신 모듈 신호 (점멸기 2번, 같은 신호를 바로 이어서 보냄)
//   IR_RECV_PIN  : 적외선 수신 모듈 신호
//
// PC -> 보드 (한 줄, 끝은 줄바꿈)
//   ID                               -> OK IRBRIDGE 1
//   SEND <종류번호> <16진값> <비트수> [반복]  예) SEND 3 F720DF 32 0
//   RAW <kHz> <마이크로초,마이크로초,...>    읽은 그대로 다시 보내기
//   PULSE <핀> <밀리초>               리모컨 버튼 자리를 대신 누를 때 (전파 방식 리모컨용)
// 보드 -> PC
//   IR <종류번호> <종류이름> <16진값> <비트수> RAW <kHz> <마이크로초,...>
//   OK ... / ERR ...
#include <Arduino.h>
#include <IRremoteESP8266.h>
#include <IRrecv.h>
#include <IRsend.h>
#include <IRutils.h>

#ifndef IR_SEND_PIN
#define IR_SEND_PIN 4
#endif
#ifndef IR_SEND2_PIN
#define IR_SEND2_PIN 6
#endif
#ifndef IR_RECV_PIN
#define IR_RECV_PIN 5
#endif

static const uint16_t kCaptureBuffer = 1024;
static const uint8_t kGapMs = 50;       // 이만큼 조용하면 신호 하나가 끝난 것으로 봄
#ifndef PULSE_PINS
#define PULSE_PINS 7, 15, 16, 17, 18, 8
#endif
#ifndef IR_RECV_PULLUP
#define IR_RECV_PULLUP 0            // 1 = 수신 핀을 보드 안에서 3.3V 쪽으로 당김 (다리 두 개짜리 검은 수광 부품을 핀과 GND 사이에 바로 꽂을 때)
#endif
static const int kPulsePins[] = {PULSE_PINS};   // PULSE 명령으로 쓸 수 있는 핀

// 같은 신호를 여러 핀으로 '동시에' 내보내 송신 전구 여러 개를 한꺼번에 켬 (빛이 개수만큼 세짐 -> 더 멀리 감)
//   NEC 와 RAW 는 이 길로 보냄. 38kHz 는 LEDC 한 채널을 모든 핀에 물려 똑같이 나감.
#ifndef IR_SEND_PINS_ALL
#define IR_SEND_PINS_ALL IR_SEND_PIN
#endif
#include "driver/gpio.h"
static const int kSendPins[] = {IR_SEND_PINS_ALL};
static const int kLedcCh = 0;
static const uint32_t kDuty = 85;                // 8비트 중 85 = 켜진 비율 3분의 1 (리모컨 보통 값)

static void multiBegin(uint16_t khz) {
  ledcSetup(kLedcCh, (uint32_t)khz * 1000, 8);
  ledcWrite(kLedcCh, 0);
  for (int p : kSendPins) {
    ledcAttachPin(p, kLedcCh);
    gpio_set_drive_capability((gpio_num_t)p, GPIO_DRIVE_CAP_3);   // 핀 출력 세기 최대
  }
}

static void multiEnd() {
  ledcWrite(kLedcCh, 0);
  for (int p : kSendPins) {
    ledcDetachPin(p);
    pinMode(p, OUTPUT);
    digitalWrite(p, LOW);
  }
}

static inline void mMark(uint32_t us) { ledcWrite(kLedcCh, kDuty); delayMicroseconds(us); }
static inline void mSpace(uint32_t us) { ledcWrite(kLedcCh, 0); delayMicroseconds(us); }

// NEC: 머리 8960 켬 / 4480 끔, 비트마다 560 켬 + (1 이면 1680, 0 이면 560) 끔, 큰 자리부터. 한 프레임 108ms
static void sendNecMulti(uint64_t value, uint16_t bits, uint16_t repeat) {
  multiBegin(38);
  uint32_t t0 = micros();
  mMark(8960); mSpace(4480);
  for (int i = bits - 1; i >= 0; i--) { mMark(560); mSpace(((value >> i) & 1) ? 1680 : 560); }
  mMark(560);
  ledcWrite(kLedcCh, 0);
  for (uint16_t r = 0; r < repeat; r++) {
    uint32_t el = micros() - t0;
    if (el < 108000) delayMicroseconds(108000 - el);
    t0 = micros();
    mMark(8960); mSpace(2240); mMark(560);
    ledcWrite(kLedcCh, 0);
  }
  multiEnd();
}

static void sendRawMulti(const uint16_t *buf, uint16_t n, uint16_t khz) {
  multiBegin(khz);
  for (uint16_t i = 0; i < n; i++) { if (i % 2 == 0) mMark(buf[i]); else mSpace(buf[i]); }
  multiEnd();
}

IRrecv irrecv(IR_RECV_PIN, kCaptureBuffer, kGapMs, true);
IRsend irsend1(IR_SEND_PIN);
#if IR_SEND2_PIN >= 0
IRsend irsend2(IR_SEND2_PIN);     // 둘째 송신 전구 (IR_SEND2_PIN 을 -1 로 두면 안 씀: 명령 하나가 절반 시간에 끝남)
#endif
IRsend irsendDc(IR_SEND_PIN, false, false);   // 보드 안 확인용: 38kHz 깜빡임 없이 켜고 끔
decode_results results;

static String line;
static uint16_t rawBuf[kCaptureBuffer];

static bool pulsePinAllowed(int pin) {
  for (int p : kPulsePins) if (p == pin) return true;
  return false;
}

static void reportReceived() {
  // 눌린 채로 있을 때 오는 반복 신호는 값이 없으므로 알리지 않는다
  if (results.repeat) return;
  Serial.print("IR ");
  Serial.print((int)results.decode_type);
  Serial.print(' ');
  Serial.print(typeToString(results.decode_type, false));
  Serial.print(' ');
  Serial.print(uint64ToString(results.value, 16));
  Serial.print(' ');
  Serial.print(results.bits);
  Serial.print(" RAW 38 ");
  // rawbuf[0] 은 신호 앞의 빈 구간이라 뺀다
  for (uint16_t i = 1; i < results.rawlen; i++) {
    if (i > 1) Serial.print(',');
    Serial.print((uint32_t)results.rawbuf[i] * kRawTick);
  }
  Serial.println();
}

static void sendBoth(decode_type_t type, uint64_t value, uint16_t bits, uint16_t repeat) {
  irrecv.disableIRIn();             // 내가 보낸 신호를 내가 다시 읽지 않게
  if (type == NEC) sendNecMulti(value, bits, repeat);
  else irsend1.send(type, value, bits, repeat);
#if IR_SEND2_PIN >= 0
  delay(40);
  irsend2.send(type, value, bits, repeat);
#endif
  delay(10);
  irrecv.enableIRIn(IR_RECV_PULLUP);
}

static void sendRawBoth(uint16_t khz, uint16_t n) {
  irrecv.disableIRIn();
  sendRawMulti(rawBuf, n, khz);
#if IR_SEND2_PIN >= 0
  delay(40);
  irsend2.sendRaw(rawBuf, n, khz);
#endif
  delay(10);
  irrecv.enableIRIn(IR_RECV_PULLUP);
}

static void handleLine(String s) {
  s.trim();
  if (!s.length()) return;
  int sp = s.indexOf(' ');
  String cmd = sp < 0 ? s : s.substring(0, sp);
  String rest = sp < 0 ? "" : s.substring(sp + 1);
  cmd.toUpperCase();
  rest.trim();

  if (cmd == "ID") {
    Serial.println("OK IRBRIDGE 1");
  } else if (cmd == "PIN") {
    // 수신 핀 상태 보기: 2초 동안 낮은 쪽으로 떨어진 비율과 바뀐 횟수 (부품 방향, 리모컨 방식 확인용)
    irrecv.disableIRIn();
    pinMode(IR_RECV_PIN, IR_RECV_PULLUP ? INPUT_PULLUP : INPUT);
    uint32_t lows = 0, total = 0, edges = 0;
    int last = digitalRead(IR_RECV_PIN);
    uint32_t t0 = millis();
    while (millis() - t0 < 2000) {
      int v = digitalRead(IR_RECV_PIN);
      if (v != last) { edges++; last = v; }
      if (!v) lows++;
      total++;
    }
    irrecv.enableIRIn(IR_RECV_PULLUP);
    Serial.printf("OK PIN low%%=%lu edges=%lu samples=%lu\n", (unsigned long)(lows * 100ULL / total), (unsigned long)edges, (unsigned long)total);
  } else if (cmd == "LOOP") {
    // 보드 안에서 확인: 수신을 켜 둔 채로 NEC 값 하나를 송신 전구로 내보낸다. 수신 쪽이 읽으면 뒤이어 IR 줄이 나온다.
    // 같이, 전구를 켰을 때와 껐을 때 수신 핀이 낮은 쪽으로 떨어진 비율도 알려 준다.
    uint64_t value = strtoull(rest.c_str(), nullptr, 16);
    if (!value) value = 0xF7C03F;
    irrecv.disableIRIn();
    pinMode(IR_RECV_PIN, IR_RECV_PULLUP ? INPUT_PULLUP : INPUT);
    uint32_t lowOn = 0, lowOff = 0, n = 0;
    for (uint32_t i = 0; i < 20000; i++) {           // 약 0.5초, 38kHz 로 깜빡이며 켜 둠
      digitalWrite(IR_SEND_PIN, HIGH); delayMicroseconds(12);
      digitalWrite(IR_SEND_PIN, LOW);  delayMicroseconds(12);
      if (i > 2000) { if (!digitalRead(IR_RECV_PIN)) lowOn++; n++; }
    }
    delay(20);
    for (uint32_t i = 0; i < n; i++) { if (!digitalRead(IR_RECV_PIN)) lowOff++; delayMicroseconds(24); }
    // 깜빡임 없이 계속 켠 상태 (빛이 두 배, 느린 수광 부품도 따라옴)
    uint32_t lowDc = 0;
    digitalWrite(IR_SEND_PIN, HIGH);
    delay(50);
    for (uint32_t i = 0; i < n; i++) { if (!digitalRead(IR_RECV_PIN)) lowDc++; delayMicroseconds(24); }
    digitalWrite(IR_SEND_PIN, LOW);
    Serial.printf("OK LOOP on%%=%lu off%%=%lu steady%%=%lu\n", (unsigned long)(lowOn * 100ULL / n), (unsigned long)(lowOff * 100ULL / n), (unsigned long)(lowDc * 100ULL / n));
    irrecv.enableIRIn(IR_RECV_PULLUP);
    delay(100);
    irsendDc.sendNEC(value, 32, 0);                  // 깜빡임 없이 보냄: 값과 길이가 맞는지만 보는 용도
    delay(150);
    irsend1.sendNEC(value, 32, 0);
  } else if (cmd == "SEND") {
    int a = rest.indexOf(' ');
    int b = a < 0 ? -1 : rest.indexOf(' ', a + 1);
    if (a < 0 || b < 0) { Serial.println("ERR SEND <type> <hex> <bits> [repeat]"); return; }
    int c = rest.indexOf(' ', b + 1);
    int type = rest.substring(0, a).toInt();
    uint64_t value = strtoull(rest.substring(a + 1, b).c_str(), nullptr, 16);
    int bits = (c < 0 ? rest.substring(b + 1) : rest.substring(b + 1, c)).toInt();
    int repeat = c < 0 ? 0 : rest.substring(c + 1).toInt();
    if (type <= 0 || bits <= 0 || bits > 64 || repeat < 0 || repeat > 10) { Serial.println("ERR range"); return; }
    sendBoth((decode_type_t)type, value, (uint16_t)bits, (uint16_t)repeat);
    Serial.println("OK SEND");
  } else if (cmd == "RAW") {
    int a = rest.indexOf(' ');
    if (a < 0) { Serial.println("ERR RAW <khz> <us,us,...>"); return; }
    int khz = rest.substring(0, a).toInt();
    if (khz < 30 || khz > 60) { Serial.println("ERR khz"); return; }
    uint16_t n = 0;
    int pos = a + 1;
    while (pos < (int)rest.length() && n < kCaptureBuffer) {
      int comma = rest.indexOf(',', pos);
      String tok = comma < 0 ? rest.substring(pos) : rest.substring(pos, comma);
      long v = tok.toInt();
      if (v <= 0 || v > 65000) { Serial.println("ERR value"); return; }
      rawBuf[n++] = (uint16_t)v;
      if (comma < 0) break;
      pos = comma + 1;
    }
    if (n < 4) { Serial.println("ERR short"); return; }
    sendRawBoth((uint16_t)khz, n);
    Serial.println("OK RAW");
  } else if (cmd == "PULSE") {
    int a = rest.indexOf(' ');
    if (a < 0) { Serial.println("ERR PULSE <pin> <ms>"); return; }
    int pin = rest.substring(0, a).toInt();
    int ms = rest.substring(a + 1).toInt();
    if (!pulsePinAllowed(pin) || ms < 10 || ms > 2000) { Serial.println("ERR range"); return; }
    digitalWrite(pin, HIGH);
    delay(ms);
    digitalWrite(pin, LOW);
    Serial.println("OK PULSE");
  } else {
    Serial.println("ERR unknown");
  }
}

void setup() {
  Serial.setRxBufferSize(8192);     // RAW 한 줄이 길다 (begin 보다 먼저 불러야 적용됨)
  Serial.begin(115200);
  for (int p : kPulsePins) { pinMode(p, OUTPUT); digitalWrite(p, LOW); }
  irsend1.begin();
  multiEnd();                       // 송신 핀 모두 꺼 둠
#if IR_SEND2_PIN >= 0
  irsend2.begin();
#endif
  irrecv.setUnknownThreshold(12);
  irrecv.enableIRIn(IR_RECV_PULLUP);
  line.reserve(8192);
  Serial.println("OK IRBRIDGE 1");
}

void loop() {
  while (Serial.available()) {
    char ch = (char)Serial.read();
    if (ch == '\n' || ch == '\r') {
      if (line.length()) { handleLine(line); line = ""; }
    } else if (line.length() < 8000) {
      line += ch;
    }
  }
  if (irrecv.decode(&results)) {
    reportReceived();
    irrecv.resume();
  }
}
