// E-paper status pet for an Unraid server.
// script.sh decides what to show and POSTs it as plain text, one KEY=value per line:
//   MOOD  happy|warn|panic|busy|sleep|hurt|popcorn|wave   DARK  1 = black top (alerts)
//   T1 T2 T3  title, subtitle, small line   C1..C4  label|value   UP APPS STREAK ACC HAT DO TIME
//   DO    what it is doing when all is good: coffee|reading|music|juggle|workout|plant|snack|stars|wink
// The board only draws, plus what has to work without the server: the no-data screen,
// full refreshes against ghosting, the blink and the activity animations.
// render_dashboard.py mirrors drawScreen() to preview it on a PC: keep them in sync.

#include <WiFi.h>
#include <WebServer.h>
#include <ArduinoOTA.h>
#include <GxEPD2_BW.h>
#include <Fonts/FreeSansBold18pt7b.h>
#include <Fonts/FreeSansBold12pt7b.h>
#include <Fonts/FreeSansBold9pt7b.h>
#include <Fonts/FreeSans9pt7b.h>
#include <Fonts/TomThumb.h>
#include "config.h"  // copy config.example.h to config.h

#define EPD_CS   5
#define EPD_DC   17
#define EPD_RST  16
#define EPD_BUSY 4

GxEPD2_BW<GxEPD2_213_BN, GxEPD2_213_BN::HEIGHT> display(GxEPD2_213_BN(EPD_CS, EPD_DC, EPD_RST, EPD_BUSY));
WebServer server(80);

const unsigned long NO_DATA_MS = 15UL * 60 * 1000;  // 3 missed updates
const int FULL_REFRESH_EVERY = 24;                  // partial updates between full refreshes (~2 h)
const uint16_t BLACK = GxEPD_BLACK, WHITE = GxEPD_WHITE;

String payload;           // last thing the script sent
String onScreen;          // what is drawn now ("STALE\n" + payload when showing no data)
bool newData = false;
unsigned long lastPost = 0;
int partials = 0;
bool darkOnScreen = false;

// ---------- payload ----------
String field(const String& p, const char* key) {
  String k = String(key) + "=";
  int i = p.startsWith(k) ? 0 : p.indexOf("\n" + k);
  if (i < 0) return "";
  if (p[i] == '\n') i++;
  i += k.length();
  int e = p.indexOf('\n', i);
  String v = p.substring(i, e < 0 ? p.length() : e);
  v.trim();
  return v;
}

// ---------- text that always fits ----------
int textW(const GFXfont* f, const String& s) {
  int w = 0;
  for (char c : s)
    if (c >= f->first && c <= f->last) w += pgm_read_byte(&f->glyph[c - f->first].xAdvance);
  return w;
}

// Draw s in the first font that fits maxW; if none fits, truncate in the last one. align: 0 left, 1 centre, 2 right
void fitText(int x, int y, int maxW, String s, const GFXfont* const* fonts, int n, uint16_t color, int align = 0) {
  const GFXfont* f = fonts[n - 1];
  for (int i = 0; i < n; i++)
    if (textW(fonts[i], s) <= maxW) { f = fonts[i]; break; }
  if (textW(f, s) > maxW) {
    while (s.length() && textW(f, s + "..") > maxW) s.remove(s.length() - 1);
    s += "..";
  }
  int w = textW(f, s);
  display.setFont(f);
  display.setTextColor(color);
  display.setCursor(x - (align == 2 ? w : align == 1 ? w / 2 : 0), y);
  display.print(s);
}

const GFXfont* const TITLE[] = {&FreeSansBold18pt7b, &FreeSansBold12pt7b, &FreeSansBold9pt7b};
const GFXfont* const SUB[]   = {&FreeSans9pt7b, &TomThumb};
const GFXfont* const SMALL[] = {&TomThumb};
const GFXfont* const VALUE[] = {&FreeSansBold12pt7b, &FreeSansBold9pt7b};

// ---------- small drawing helpers ----------
void thick(int x0, int y0, int x1, int y1, int w, uint16_t c) {
  for (int o = -(w / 2); o < w - w / 2; o++) {
    if (abs(x1 - x0) > abs(y1 - y0)) display.drawLine(x0, y0 + o, x1, y1 + o, c);
    else display.drawLine(x0 + o, y0, x1 + o, y1, c);
  }
}

void hatch(int x, int y, int w, int h, int step, uint16_t c) {
  for (int yy = y; yy < y + h; yy++)
    for (int xx = x; xx < x + w; xx++)
      if ((xx + yy) % step == 0) display.drawPixel(xx, yy, c);
}

// ---------- idle activities: props, f = animation frame 0/1 ----------
void note(int x, int y, uint16_t c) {  // a music note
  display.fillCircle(x, y, 2, c);
  display.drawFastVLine(x + 2, y - 7, 7, c);
  display.drawLine(x + 2, y - 7, x + 5, y - 4, c);
}

void sparkle(int x, int y, int r, uint16_t c) {  // four-pointed star
  display.drawFastHLine(x - r, y, 2 * r + 1, c);
  display.drawFastVLine(x, y - r, 2 * r + 1, c);
  if (r > 2) display.fillRect(x - 1, y - 1, 3, 3, c);
}

void drawAct(const String& act, int f, uint16_t fg, uint16_t bg) {
  if (act == "coffee") {  // mug in the right hand, steam rising
    thick(57, 52, 61, 50, 3, fg);
    display.fillRoundRect(59, 43, 7, 10, 2, fg);
    display.drawRect(65, 45, 4, 5, fg);
    for (int i = 0; i < 2; i++)
      for (int y = 31; y < 41; y++) display.drawPixel(60 + 4 * i + (y / 3 + i + f) % 2, y, fg);
  } else if (act == "reading") {  // open book over the drive bays, a page turning
    display.fillRect(19, 49, 33, 14, bg);
    display.drawRect(19, 49, 17, 14, fg);
    display.drawRect(35, 49, 17, 14, fg);
    for (int y = 53; y <= 59; y += 3) {
      display.drawFastHLine(22, y, 11, fg);
      display.drawFastHLine(38, y, 11, fg);
    }
    if (f) {
      display.fillTriangle(35, 49, 35, 62, 43, 46, bg);
      display.drawLine(35, 49, 43, 46, fg);
      display.drawLine(43, 46, 35, 62, fg);
    }
  } else if (act == "music") {  // headphones, notes floating up
    display.drawCircleHelper(35, 23, 21, 1 | 2, fg);
    display.drawCircleHelper(35, 23, 22, 1 | 2, fg);
    display.fillRoundRect(8, 24, 6, 14, 2, fg);
    display.fillRoundRect(56, 24, 6, 14, 2, fg);
    note(62, 18 - 6 * f, fg);
    note(4, 12 + 6 * f, fg);
  } else if (act == "juggle") {  // bits: 1 = full, 0 = hollow
    thick(12, 40, 5, 22, 3, fg);
    thick(58, 40, 65, 22, 3, fg);
    const int up[][2] = {{10, 12}, {35, 3}, {60, 12}}, down[][2] = {{20, 5}, {35, 12}, {50, 5}};
    for (int i = 0; i < 3; i++) {
      const int* b = f ? up[i] : down[i];
      display.fillCircle(b[0], b[1], 3, fg);
      if (i == 1) display.fillCircle(b[0], b[1], 1, bg);
    }
  } else if (act == "workout") {  // dumbbell over the head
    int y = f ? 5 : 11;
    thick(12, 40, 9, y, 3, fg);
    thick(58, 40, 61, y, 3, fg);
    display.fillRect(4, y - 1, 62, 3, fg);
    display.fillRect(1, y - 5, 5, 11, fg);
    display.fillRect(64, y - 5, 5, 11, fg);
  } else if (act == "plant") {  // a little plant on the left that grows a flower
    display.fillTriangle(0, 61, 10, 61, 8, 71, fg);
    display.fillTriangle(0, 61, 2, 71, 8, 71, fg);
    int top = f ? 40 : 50;
    display.drawFastVLine(5, top, 61 - top, fg);
    display.fillCircle(3, top + 6, 2, fg);
    display.fillCircle(7, top + 9, 2, fg);
    if (f) {
      display.fillCircle(5, top - 2, 4, fg);
      display.fillCircle(5, top - 2, 1, bg);
    } else display.fillCircle(5, top, 2, fg);
  } else if (act == "snack") {  // cookie, bite taken on the second frame
    thick(57, 52, 60, 46, 3, fg);
    display.fillCircle(62, 41, 6, fg);
    display.drawPixel(60, 39, bg);
    display.drawPixel(64, 43, bg);
    display.drawPixel(62, 37, bg);
    if (f) {
      display.fillCircle(57, 37, 3, bg);
      display.drawPixel(60, 56, fg);  // crumbs
      display.drawPixel(63, 60, fg);
      display.drawPixel(58, 63, fg);
    }
  } else if (act == "stars") {  // twinkling stars above
    const int pts[][2] = {{5, 7}, {21, 4}, {50, 5}, {63, 15}, {5, 42}, {63, 32}};
    for (int i = 0; i < 6; i++) sparkle(pts[i][0], pts[i][1], (i + f) % 2 ? 3 : 1, fg);
  } else if (act == "wink") {  // sparkle by the eye
    sparkle(62, 20, f ? 5 : 2, fg);
    sparkle(66, 30, f ? 1 : 2, fg);
  }
}

// ---------- the pet ----------
void drawPet(const String& mood, const String& acc, const String& hat, bool eyesShut, bool dark,
             const String& act, int frame) {
  uint16_t fg = dark ? WHITE : BLACK, bg = dark ? BLACK : WHITE;

  if (acc.indexOf("umbrella") >= 0) {  // drawn first: the case covers the handle
    display.fillCircle(35, 16, 15, fg);
    display.fillRect(19, 17, 33, 16, bg);
    for (int sx = 25; sx <= 45; sx += 10) display.fillCircle(sx, 16, 4, bg);
    display.drawFastVLine(35, 0, 2, fg);
    for (int i = 0; i < 3; i++) display.drawLine(5, 22 + i * 14, 3, 27 + i * 14, fg);  // rain
  }

  display.fillRoundRect(12, 18, 46, 48, 6, fg);  // case
  display.fillRoundRect(17, 23, 36, 24, 5, bg);  // face
  display.fillRect(18, 52, 34, 2, bg);           // drive bays
  display.fillRect(18, 57, 34, 2, bg);
  display.fillCircle(50, 61, 1, bg);             // power LED
  display.fillRect(19, 66, 8, 5, fg);            // feet
  display.fillRect(43, 66, 8, 5, fg);

  if (acc.indexOf("frost") >= 0) {
    display.fillRoundRect(9, 12, 52, 11, 5, fg);  // snow cap
    display.fillRoundRect(10, 13, 50, 9, 4, bg);
    display.fillCircle(22, 22, 2, bg);
    display.fillCircle(41, 23, 2, bg);
    const int flakes[][2] = {{4, 8}, {4, 34}, {5, 58}};
    for (auto& p : flakes) {
      display.drawFastHLine(p[0] - 2, p[1], 5, fg);
      display.drawFastVLine(p[0], p[1] - 2, 5, fg);
    }
  }
  if (hat.length() && acc.indexOf("umbrella") < 0) {  // top hat with the Unraid version, after an upgrade
    display.fillRect(24, 0, 22, 14, fg);  // crown
    display.fillRect(14, 14, 42, 3, fg);  // brim, one pixel clear of the case
    fitText(35, 9, 20, hat, SMALL, 1, bg, 1);
  }

  // eyes
  for (int ex : {27, 43}) {
    if (mood == "gone") break;
    if (eyesShut) display.fillRect(ex - 3, 32, 7, 2, fg);
    else if (mood == "sleep") display.drawCircleHelper(ex, 30, 4, 4 | 8, fg);
    else if (mood == "panic") {
      thick(ex - 3, 29, ex + 3, 35, 2, fg);
      thick(ex - 3, 35, ex + 3, 29, 2, fg);
    } else if (mood == "busy") display.fillRect(ex - 4, 31, 8, 3, fg);
    else if (mood == "hurt") {
      display.drawCircle(ex, 32, 4, fg);
      display.drawCircle(ex, 32, 1, fg);
    } else if (mood == "popcorn" || act == "juggle" || act == "stars") {  // looking up
      display.fillCircle(ex, 30, 3, fg);
      display.drawPixel(ex, 28, bg);
    } else if (act == "coffee" || act == "music" || (act == "wink" && frame && ex == 43)) {  // ^ ^
      display.drawCircleHelper(ex, 33, 3, 1 | 2, fg);
      display.drawCircleHelper(ex, 34, 3, 1 | 2, fg);
    } else if (act == "reading") display.fillCircle(ex, 35, 2, fg);  // looking down
    else if (act == "workout") {  // > <
      int s = ex == 27 ? 1 : -1;
      thick(ex - 3 * s, 29, ex + 2 * s, 32, 2, fg);
      thick(ex + 2 * s, 32, ex - 3 * s, 35, 2, fg);
    } else if (act == "plant") {  // looking at the plant
      display.fillCircle(ex - 1, 32, 3, fg);
      display.drawPixel(ex - 2, 31, bg);
    } else {
      display.fillCircle(ex, 32, 3, fg);
      display.drawPixel(ex + 1, 31, bg);
    }
  }
  if (acc.indexOf("glasses") >= 0 && acc.indexOf("shades") < 0 && mood != "gone") {  // a year old
    display.drawCircle(27, 32, 5, fg);
    display.drawCircle(43, 32, 5, fg);
    display.drawFastHLine(32, 31, 6, fg);
  }
  if (acc.indexOf("shades") >= 0 && mood != "gone") {
    display.fillRoundRect(21, 28, 12, 8, 3, fg);
    display.fillRoundRect(37, 28, 12, 8, 3, fg);
    display.fillRect(33, 30, 4, 2, fg);
    display.drawPixel(24, 30, bg);
    display.drawPixel(40, 30, bg);
  }

  // mouth and extras
  if (act == "workout") display.fillRect(30, 40, 11, 3, fg);
  else if (act == "stars") display.drawCircle(35, 41, 2, fg);
  else if (act == "snack" && frame) display.fillCircle(35, 40, 3, fg);  // chewing
  else if (mood == "happy" || mood == "wave") {
    display.drawCircleHelper(35, 36, 6, 4 | 8, fg);
    display.drawCircleHelper(35, 36, 5, 4 | 8, fg);
  } else if (mood == "warn" || mood == "busy") display.fillRect(31, 41, 8, 2, fg);
  else if (mood == "panic") display.drawCircle(35, 41, 3, fg);
  else if (mood == "sleep") display.drawCircleHelper(35, 39, 2, 4 | 8, fg);
  else if (mood == "hurt") {
    for (int x = 29; x < 41; x += 4) {
      display.drawLine(x, 42, x + 2, 40, fg);
      display.drawLine(x + 2, 40, x + 4, 42, fg);
    }
  } else if (mood == "popcorn") display.drawCircleHelper(35, 37, 4, 4 | 8, fg);

  if (mood == "warn" || mood == "panic") {  // sweat drop
    display.fillCircle(61, 26, 2, fg);
    display.fillTriangle(59, 25, 63, 25, 61, 20, fg);
  }
  if (mood == "sleep") {
    display.setFont(&FreeSansBold9pt7b);
    display.setTextColor(fg);
    display.setCursor(61, 14);
    display.print("z");
  }
  if (mood == "wave") {
    thick(12, 40, 4, 26, 3, fg);
    thick(58, 40, 66, 26, 3, fg);
  }
  if (mood == "hurt") {  // bandage across the top corner
    thick(46, 14, 58, 26, 7, fg);
    thick(58, 14, 46, 26, 7, fg);
    thick(46, 14, 58, 26, 3, bg);
    thick(58, 14, 46, 26, 3, bg);
  }
  if (acc.indexOf("medal") >= 0) {  // new achievement: ribbon from the face, medal over the drive bays
    display.fillTriangle(29, 47, 34, 47, 35, 54, bg);
    display.fillTriangle(41, 47, 36, 47, 35, 54, bg);
    display.fillCircle(35, 58, 5, bg);
    display.drawCircle(35, 58, 3, fg);
  }
  if (mood == "popcorn") {  // bucket over the drive bays, kernels on top
    const int kernels[][2] = {{24, 48}, {30, 45}, {36, 47}, {42, 44}, {47, 48}, {33, 42}, {40, 41}};
    for (auto& k : kernels) {
      display.fillCircle(k[0], k[1], 4, bg);
      display.drawCircle(k[0], k[1], 4, fg);
    }
    display.fillTriangle(20, 50, 50, 50, 45, 74, bg);
    display.fillTriangle(20, 50, 25, 74, 45, 74, bg);
    display.drawLine(20, 50, 25, 74, fg);
    display.drawLine(50, 50, 45, 74, fg);
    display.drawFastHLine(20, 50, 31, fg);
    display.drawFastHLine(25, 74, 21, fg);
    thick(28, 51, 30, 73, 3, fg);
    thick(35, 51, 35, 73, 3, fg);
    thick(42, 51, 40, 73, 3, fg);
  }
  if (act.length()) drawAct(act, frame, fg, bg);
  if (mood == "gone") {
    hatch(12, 18, 46, 53, 3, bg);
    display.setFont(&FreeSansBold12pt7b);
    display.setTextColor(fg);
    display.setCursor(28, 43);
    display.print("?");
  }
}

// ---------- the whole screen ----------
void drawScreen(const String& p, bool stale, bool eyesShut, int frame) {
  String mood = stale ? "gone" : field(p, "MOOD");
  bool dark = stale || field(p, "DARK") == "1";
  uint16_t fg = dark ? WHITE : BLACK;
  display.setTextWrap(false);
  display.fillScreen(WHITE);
  if (dark) display.fillRect(0, 0, display.width(), 76, BLACK);

  drawPet(mood, field(p, "ACC"), stale ? "" : field(p, "HAT"), eyesShut, dark, stale ? "" : field(p, "DO"), frame);
  fitText(70, 30, 178, stale ? "No data" : field(p, "T1"), TITLE, 3, fg);
  fitText(70, 50, 178, stale ? "Last update " + field(p, "TIME") : field(p, "T2"), SUB, 2, fg);
  fitText(70, 67, 178, stale ? "SERVER OR SCRIPT DOWN?" : field(p, "T3"), SMALL, 1, fg);
  if (!dark) display.drawFastHLine(6, 77, display.width() - 12, BLACK);

  // four numbers
  int cw = display.width() / 4;
  for (int i = 0; i < 4; i++) {
    String c = field(p, ("C" + String(i + 1)).c_str());
    int bar = c.indexOf('|');
    int cx = i * cw + cw / 2;
    if (i) display.drawFastVLine(i * cw, 82, 26, BLACK);
    fitText(cx, 87, cw - 4, c.substring(0, bar), SMALL, 1, BLACK, 1);
    fitText(cx, 106, cw - 6, c.substring(bar + 1), VALUE, 2, BLACK, 1);
  }
  if (stale) hatch(0, 90, display.width(), 20, 3, WHITE);

  // footer: uptime, backup streak, apps + time
  String left = "UP " + field(p, "UP");
  fitText(3, 118, 60, left, SMALL, 1, BLACK);
  int x = 3 + textW(&TomThumb, left) + 8;
  fitText(x, 118, 40, "BACKUPS", SMALL, 1, BLACK);
  x += textW(&TomThumb, "BACKUPS") + 7;
  String streak = field(p, "STREAK");
  for (char s : streak) {
    if (s == '1') display.fillCircle(x, 115, 3, BLACK);
    else if (s == '0') {
      display.drawLine(x - 3, 112, x + 3, 118, BLACK);
      display.drawLine(x - 3, 118, x + 3, 112, BLACK);
    } else display.drawCircle(x, 115, 3, BLACK);  // no backup that week
    x += 9;
  }
  String right = stale ? "STALE" : field(p, "APPS") + " APPS  " + field(p, "TIME");
  fitText(display.width() - 3, 118, display.width() - x - 6, right, SMALL, 1, BLACK, 2);
}

void render(const String& p, bool stale, bool eyesShut, bool full, int frame = 1) {
  if (full) display.setFullWindow();
  else display.setPartialWindow(0, 0, display.width(), display.height());
  display.firstPage();
  do {
    drawScreen(p, stale, eyesShut, frame);
  } while (display.nextPage());
}

void show(const String& p, bool stale) {
  String key = stale ? "STALE\n" + p : p;
  if (key == onScreen) return;
  String mood = stale ? "gone" : field(p, "MOOD");
  // At night the sleeping screen stays put: no refresh until something else needs showing
  if (mood == "sleep" && !onScreen.startsWith("STALE") && field(onScreen, "MOOD") == "sleep") return;
  bool dark = stale || field(p, "DARK") == "1";
  bool full = dark != darkOnScreen || ++partials >= FULL_REFRESH_EVERY;
  if (full) {
    partials = 0;
    render(p, stale, false, true);
  } else if (!stale && field(p, "DO").length()) {
    for (int f = 0; f < 4; f++) {  // the activity's two poses back and forth, resting on the second
      render(p, stale, false, false, f % 2);
      delay(300);
    }
  } else {
    if (!stale && mood != "sleep") render(p, stale, true, false);  // blink: eyes shut for one frame
    render(p, stale, false, false);
  }
  display.hibernate();
  onScreen = key;
  darkOnScreen = dark;
}

// ---------- network ----------
void handleStats() {
  server.send(200, "text/plain", "OK");  // reply first: drawing takes a few seconds
  payload = server.arg("plain");
  lastPost = millis();
  newData = true;
}

void setup() {
  Serial.begin(115200);
  IPAddress ip(LOCAL_IP), gateway(GATEWAY), subnet(SUBNET);
  if (!WiFi.config(ip, gateway, subnet)) Serial.println("STA Failed to configure");
  WiFi.setAutoReconnect(true);
  WiFi.persistent(true);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  while (WiFi.status() != WL_CONNECTED) {
    delay(1000);
    Serial.println("Connecting...");
  }
  Serial.println(WiFi.localIP());

  // Start OTA before anything else, so a later bug in the display code can't lock out uploads
  ArduinoOTA.setHostname("unraid-epaper");
  ArduinoOTA.setPassword(OTA_PASSWORD);
  ArduinoOTA.begin();

  display.init();
  display.setRotation(3);
  render("MOOD=sleep\nT1=Hello!\nT2=Waiting for data\nT3=EVERY 5 MINUTES", false, false, true);
  display.hibernate();

  server.on("/stats", HTTP_POST, handleStats);
  server.begin();
}

void loop() {
  ArduinoOTA.handle();

  // Retry every 30 s without blocking, so the no-data screen and OTA keep working
  static unsigned long lastReconnect = 0;
  if (WiFi.status() != WL_CONNECTED && millis() - lastReconnect > 30000) {
    WiFi.reconnect();
    lastReconnect = millis();
  }

  server.handleClient();

  if (newData) {
    newData = false;
    show(payload, false);
  } else if (payload.length() && millis() - lastPost > NO_DATA_MS) {
    show(payload, true);
  }
}
