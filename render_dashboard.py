"""Preview the e-paper screen on a PC, pixel for pixel: real Adafruit GFX font data, ports of
its text and shape routines, and a line-by-line copy of the sketch's drawScreen().

    python render_dashboard.py [payload.txt] [out.png]     (payload: what script.sh dry-run prints)
    python render_dashboard.py --stale payload.txt out.png (the board's no-data screen)

Keep drawScreen() and friends in sync with the sketch."""
import re, struct, sys, zlib
from pathlib import Path

GFX = Path.home() / "Documents/Arduino/libraries/Adafruit_GFX_Library/src"
W, H = 250, 122  # GxEPD2_213_BN with setRotation(3)


def c_bytes(text, name):
    body = re.search(name + r"\[\]\s*PROGMEM\s*=\s*\{(.*?)\};", text, re.S).group(1)
    body = re.sub(r"//[^\n]*|/\*.*?\*/", "", body, flags=re.S)
    return [int(x, 0) for x in re.findall(r"0x[0-9A-Fa-f]+|\d+", body)]


def load_font(name):
    t = (GFX / "Fonts" / f"{name}.h").read_text()
    bm = c_bytes(t, name + "Bitmaps")
    gl = [tuple(map(int, g)) for g in re.findall(
        r"\{\s*(\d+),\s*(\d+),\s*(\d+),\s*(\d+),\s*(-?\d+),\s*(-?\d+)\s*\}", t)]
    first = int(re.search(name + r"Glyphs,\s*(0x[0-9A-Fa-f]+)", t).group(1), 16)
    return {"bm": bm, "gl": gl, "first": first}


CLASSIC = c_bytes((GFX / "glcdfont.c").read_text(), "font")


class Display:
    def __init__(self):
        self.px = [[0] * W for _ in range(H)]  # 1 = black
        self.cx = self.cy = 0
        self.font = None
        self.tc = 1
        self.width, self.height = W, H

    # Colors: 1 = GxEPD_BLACK, 0 = GxEPD_WHITE. Shapes are ports of Adafruit_GFX.cpp.
    def pixel(self, x, y, c=1):
        if 0 <= x < W and 0 <= y < H:
            self.px[y][x] = c
    drawPixel = pixel

    def fillRect(self, x, y, w, h, c=1):
        for yy in range(y, y + h):
            for xx in range(x, x + w):
                self.pixel(xx, yy, c)

    def drawFastHLine(self, x, y, w, c=1): self.fillRect(x, y, w, 1, c)
    def drawFastVLine(self, x, y, h, c=1): self.fillRect(x, y, 1, h, c)
    def fillScreen(self, c): self.fillRect(0, 0, W, H, c)
    def setTextColor(self, c): self.tc = c

    def drawRect(self, x, y, w, h, c=1):
        self.fillRect(x, y, w, 1, c); self.fillRect(x, y + h - 1, w, 1, c)
        self.fillRect(x, y, 1, h, c); self.fillRect(x + w - 1, y, 1, h, c)

    def drawLine(self, x0, y0, x1, y1, c=1):
        steep = abs(y1 - y0) > abs(x1 - x0)
        if steep:
            x0, y0, x1, y1 = y0, x0, y1, x1
        if x0 > x1:
            x0, x1, y0, y1 = x1, x0, y1, y0
        dx, dy = x1 - x0, abs(y1 - y0)
        err, ystep = dx // 2, 1 if y0 < y1 else -1
        for x in range(x0, x1 + 1):
            self.pixel(y0, x, c) if steep else self.pixel(x, y0, c)
            err -= dy
            if err < 0:
                y0 += ystep
                err += dx

    def _circle_steps(self, r):
        f, ddx, ddy, x, y = 1 - r, 1, -2 * r, 0, r
        while x < y:
            if f >= 0:
                y -= 1; ddy += 2; f += ddy
            x += 1; ddx += 2; f += ddx
            yield x, y

    def drawCircleHelper(self, x0, y0, r, corner, c=1):
        for x, y in self._circle_steps(r):
            if corner & 4: self.pixel(x0 + x, y0 + y, c); self.pixel(x0 + y, y0 + x, c)
            if corner & 2: self.pixel(x0 + x, y0 - y, c); self.pixel(x0 + y, y0 - x, c)
            if corner & 8: self.pixel(x0 - y, y0 + x, c); self.pixel(x0 - x, y0 + y, c)
            if corner & 1: self.pixel(x0 - y, y0 - x, c); self.pixel(x0 - x, y0 - y, c)

    def drawCircle(self, x0, y0, r, c=1):
        for p in ((x0, y0 + r), (x0, y0 - r), (x0 + r, y0), (x0 - r, y0)):
            self.pixel(*p, c)
        self.drawCircleHelper(x0, y0, r, 15, c)

    def fillCircleHelper(self, x0, y0, r, corners, delta, c=1):
        px, py, delta = 0, r, delta + 1
        for x, y in self._circle_steps(r):
            if x < y + 1:
                if corners & 1: self.drawFastVLine(x0 + x, y0 - y, 2 * y + delta, c)
                if corners & 2: self.drawFastVLine(x0 - x, y0 - y, 2 * y + delta, c)
            if y != py:
                if corners & 1: self.drawFastVLine(x0 + py, y0 - px, 2 * px + delta, c)
                if corners & 2: self.drawFastVLine(x0 - py, y0 - px, 2 * px + delta, c)
                py = y
            px = x

    def fillCircle(self, x0, y0, r, c=1):
        self.drawFastVLine(x0, y0 - r, 2 * r + 1, c)
        self.fillCircleHelper(x0, y0, r, 3, 0, c)

    def drawRoundRect(self, x, y, w, h, r, c=1):
        r = min(r, min(w, h) // 2)
        self.drawFastHLine(x + r, y, w - 2 * r, c); self.drawFastHLine(x + r, y + h - 1, w - 2 * r, c)
        self.drawFastVLine(x, y + r, h - 2 * r, c); self.drawFastVLine(x + w - 1, y + r, h - 2 * r, c)
        self.drawCircleHelper(x + r, y + r, r, 1, c); self.drawCircleHelper(x + w - r - 1, y + r, r, 2, c)
        self.drawCircleHelper(x + w - r - 1, y + h - r - 1, r, 4, c); self.drawCircleHelper(x + r, y + h - r - 1, r, 8, c)

    def fillRoundRect(self, x, y, w, h, r, c=1):
        r = min(r, min(w, h) // 2)
        self.fillRect(x + r, y, w - 2 * r, h, c)
        self.fillCircleHelper(x + w - r - 1, y + r, r, 1, h - 2 * r - 1, c)
        self.fillCircleHelper(x + r, y + r, r, 2, h - 2 * r - 1, c)

    def fillTriangle(self, x0, y0, x1, y1, x2, y2, c=1):
        (x0, y0), (x1, y1), (x2, y2) = sorted(((x0, y0), (x1, y1), (x2, y2)), key=lambda p: p[1])
        if y0 == y2:
            a, b = min(x0, x1, x2), max(x0, x1, x2)
            return self.drawFastHLine(a, y0, b - a + 1, c)
        cdiv = lambda n, d: int(n / d)  # C integer division truncates toward zero
        last = y1 if y1 == y2 else y1 - 1
        y = y0
        while y <= last:
            a, b = x0 + cdiv((x1 - x0) * (y - y0), y1 - y0), x0 + cdiv((x2 - x0) * (y - y0), y2 - y0)
            self.drawFastHLine(min(a, b), y, abs(b - a) + 1, c); y += 1
        while y <= y2:
            a, b = x1 + cdiv((x2 - x1) * (y - y1), y2 - y1), x0 + cdiv((x2 - x0) * (y - y0), y2 - y0)
            self.drawFastHLine(min(a, b), y, abs(b - a) + 1, c); y += 1

    def textWidth(self, s):  # advance width, what getTextBounds-based alignment needs
        f = self.font
        return 6 * len(s) if not f else sum(f["gl"][ord(ch) - f["first"]][3] for ch in s)

    def setCursor(self, x, y):
        self.cx, self.cy = x, y

    def setFont(self, f):  # same baseline shift as Adafruit_GFX::setFont
        if f and not self.font:
            self.cy += 6
        elif not f and self.font:
            self.cy -= 6
        self.font = f

    def print(self, s):
        for ch in str(s):
            self.write(ord(ch))

    def write(self, c):
        f = self.font
        if not f:
            if self.cx + 6 > W:
                self.cx, self.cy = 0, self.cy + 8
            for i in range(5):
                line = CLASSIC[c * 5 + i]
                for j in range(8):
                    if line >> j & 1:
                        self.pixel(self.cx + i, self.cy + j, self.tc)
            self.cx += 6
            return
        bo, w, h, xa, xo, yo = f["gl"][c - f["first"]]
        if w and h:
            bit = 0
            for yy in range(h):
                for xx in range(w):
                    if f["bm"][bo + bit // 8] & (0x80 >> (bit % 8)):
                        self.pixel(self.cx + xo + xx, self.cy + yo + yy, self.tc)
                    bit += 1
        self.cx += xa

    def png(self, path, scale=4, ink=(26, 26, 26), paper=(232, 230, 223)):
        rows = b"".join(
            b"\0" + bytes(v for p in row for v in (ink if p else paper) * scale) * 1
            for row in self.px for _ in range(scale))
        def chunk(t, d):
            return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
        Path(path).write_bytes(b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", W * scale, H * scale, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))



SB18, SB12, SB9 = (load_font(f"FreeSansBold{s}pt7b") for s in (18, 12, 9))
S9, THUMB = load_font("FreeSans9pt7b"), load_font("TomThumb")
TITLE, SUB, SMALL, VALUE = [SB18, SB12, SB9], [S9, THUMB], [THUMB], [SB12, SB9]
BLACK, WHITE = 1, 0


def field(p, key):
    k = key + "="
    i = 0 if p.startswith(k) else p.find("\n" + k)
    if i < 0:
        return ""
    if p[i] == "\n":
        i += 1
    i += len(k)
    e = p.find("\n", i)
    return p[i:e if e >= 0 else None].strip()


def textW(f, s):
    return sum(f["gl"][ord(c) - f["first"]][3] for c in s if f["first"] <= ord(c) < f["first"] + len(f["gl"]))


def fitText(d, x, y, maxW, s, fonts, color, align=0):
    f = next((f for f in fonts if textW(f, s) <= maxW), fonts[-1])
    if textW(f, s) > maxW:
        while s and textW(f, s + "..") > maxW:
            s = s[:-1]
        s += ".."
    w = textW(f, s)
    d.setFont(f); d.setTextColor(color)
    d.setCursor(x - (w if align == 2 else w // 2 if align == 1 else 0), y)
    d.print(s)


def thick(d, x0, y0, x1, y1, w, c):
    for o in range(-(w // 2), w - w // 2):
        if abs(x1 - x0) > abs(y1 - y0):
            d.drawLine(x0, y0 + o, x1, y1 + o, c)
        else:
            d.drawLine(x0 + o, y0, x1 + o, y1, c)


def hatch(d, x, y, w, h, step, c):
    for yy in range(y, y + h):
        for xx in range(x, x + w):
            if (xx + yy) % step == 0:
                d.drawPixel(xx, yy, c)


def drawPet(d, mood, acc, hat, eyesShut, dark, act="", frame=1):
    fg, bg = (WHITE, BLACK) if dark else (BLACK, WHITE)
    if "umbrella" in acc:
        d.fillCircle(35, 16, 15, fg)
        d.fillRect(19, 17, 33, 16, bg)
        for sx in (25, 35, 45): d.fillCircle(sx, 16, 4, bg)
        d.drawFastVLine(35, 0, 2, fg)
        for i in range(3): d.drawLine(5, 22 + i * 14, 3, 27 + i * 14, fg)

    d.fillRoundRect(12, 18, 46, 48, 6, fg)
    d.fillRoundRect(17, 23, 36, 24, 5, bg)
    d.fillRect(18, 52, 34, 2, bg)
    d.fillRect(18, 57, 34, 2, bg)
    d.fillCircle(50, 61, 1, bg)
    d.fillRect(19, 66, 8, 5, fg)
    d.fillRect(43, 66, 8, 5, fg)

    if "frost" in acc:
        d.fillRoundRect(9, 12, 52, 11, 5, fg); d.fillRoundRect(10, 13, 50, 9, 4, bg)
        d.fillCircle(22, 22, 2, bg); d.fillCircle(41, 23, 2, bg)
        for px, py in ((4, 8), (4, 34), (5, 58)):
            d.drawFastHLine(px - 2, py, 5, fg); d.drawFastVLine(px, py - 2, 5, fg)
    if hat and "umbrella" not in acc:
        d.fillRect(24, 0, 22, 14, fg); d.fillRect(14, 14, 42, 3, fg)
        fitText(d, 35, 9, 20, hat, SMALL, bg, 1)

    for ex in (27, 43):
        if mood == "gone": break
        if eyesShut: d.fillRect(ex - 3, 32, 7, 2, fg)
        elif mood == "sleep": d.drawCircleHelper(ex, 30, 4, 4 | 8, fg)
        elif mood == "panic":
            thick(d, ex - 3, 29, ex + 3, 35, 2, fg); thick(d, ex - 3, 35, ex + 3, 29, 2, fg)
        elif mood == "busy": d.fillRect(ex - 4, 31, 8, 3, fg)
        elif mood == "hurt":
            d.drawCircle(ex, 32, 4, fg); d.drawCircle(ex, 32, 1, fg)
        elif mood == "popcorn" or act in ("juggle", "stars"):
            d.fillCircle(ex, 30, 3, fg); d.drawPixel(ex, 28, bg)
        elif act in ("coffee", "music") or (act == "wink" and frame and ex == 43):
            d.drawCircleHelper(ex, 33, 3, 1 | 2, fg); d.drawCircleHelper(ex, 34, 3, 1 | 2, fg)
        elif act == "reading": d.fillCircle(ex, 35, 2, fg)
        elif act == "workout":
            s = 1 if ex == 27 else -1
            thick(d, ex - 3 * s, 29, ex + 2 * s, 32, 2, fg); thick(d, ex + 2 * s, 32, ex - 3 * s, 35, 2, fg)
        elif act == "plant":
            d.fillCircle(ex - 1, 32, 3, fg); d.drawPixel(ex - 2, 31, bg)
        else:
            d.fillCircle(ex, 32, 3, fg); d.drawPixel(ex + 1, 31, bg)
    if "glasses" in acc and "shades" not in acc and mood != "gone":
        d.drawCircle(27, 32, 5, fg); d.drawCircle(43, 32, 5, fg); d.drawFastHLine(32, 31, 6, fg)
    if "shades" in acc and mood != "gone":
        d.fillRoundRect(21, 28, 12, 8, 3, fg); d.fillRoundRect(37, 28, 12, 8, 3, fg)
        d.fillRect(33, 30, 4, 2, fg); d.drawPixel(24, 30, bg); d.drawPixel(40, 30, bg)

    if act == "workout": d.fillRect(30, 40, 11, 3, fg)
    elif act == "stars": d.drawCircle(35, 41, 2, fg)
    elif act == "snack" and frame: d.fillCircle(35, 40, 3, fg)
    elif mood in ("happy", "wave"):
        d.drawCircleHelper(35, 36, 6, 4 | 8, fg); d.drawCircleHelper(35, 36, 5, 4 | 8, fg)
    elif mood in ("warn", "busy"): d.fillRect(31, 41, 8, 2, fg)
    elif mood == "panic": d.drawCircle(35, 41, 3, fg)
    elif mood == "sleep": d.drawCircleHelper(35, 39, 2, 4 | 8, fg)
    elif mood == "hurt":
        for x in range(29, 41, 4):
            d.drawLine(x, 42, x + 2, 40, fg); d.drawLine(x + 2, 40, x + 4, 42, fg)
    elif mood == "popcorn": d.drawCircleHelper(35, 37, 4, 4 | 8, fg)

    if mood in ("warn", "panic"):
        d.fillCircle(61, 26, 2, fg); d.fillTriangle(59, 25, 63, 25, 61, 20, fg)
    if mood == "sleep":
        d.setFont(SB9); d.setTextColor(fg); d.setCursor(61, 14); d.print("z")
    if mood == "wave":
        thick(d, 12, 40, 4, 26, 3, fg); thick(d, 58, 40, 66, 26, 3, fg)
    if mood == "hurt":
        thick(d, 46, 14, 58, 26, 7, fg); thick(d, 58, 14, 46, 26, 7, fg)
        thick(d, 46, 14, 58, 26, 3, bg); thick(d, 58, 14, 46, 26, 3, bg)
    if "medal" in acc:
        d.fillTriangle(29, 47, 34, 47, 35, 54, bg); d.fillTriangle(41, 47, 36, 47, 35, 54, bg)
        d.fillCircle(35, 58, 5, bg); d.drawCircle(35, 58, 3, fg)
    if mood == "popcorn":
        for kx, ky in ((24, 48), (30, 45), (36, 47), (42, 44), (47, 48), (33, 42), (40, 41)):
            d.fillCircle(kx, ky, 4, bg); d.drawCircle(kx, ky, 4, fg)
        d.fillTriangle(20, 50, 50, 50, 45, 74, bg); d.fillTriangle(20, 50, 25, 74, 45, 74, bg)
        d.drawLine(20, 50, 25, 74, fg); d.drawLine(50, 50, 45, 74, fg)
        d.drawFastHLine(20, 50, 31, fg); d.drawFastHLine(25, 74, 21, fg)
        thick(d, 28, 51, 30, 73, 3, fg); thick(d, 35, 51, 35, 73, 3, fg); thick(d, 42, 51, 40, 73, 3, fg)
    if act: drawAct(d, act, frame, fg, bg)
    if mood == "gone":
        hatch(d, 12, 18, 46, 53, 3, bg)
        d.setFont(SB12); d.setTextColor(fg); d.setCursor(28, 43); d.print("?")


def note(d, x, y, c):  # a music note
    d.fillCircle(x, y, 2, c); d.drawFastVLine(x + 2, y - 7, 7, c); d.drawLine(x + 2, y - 7, x + 5, y - 4, c)


def sparkle(d, x, y, r, c):  # four-pointed star
    d.drawFastHLine(x - r, y, 2 * r + 1, c); d.drawFastVLine(x, y - r, 2 * r + 1, c)
    if r > 2: d.fillRect(x - 1, y - 1, 3, 3, c)


def drawAct(d, act, f, fg, bg):  # props for the idle activities; f = animation frame 0/1
    if act == "coffee":  # mug in the right hand, steam rising
        thick(d, 57, 52, 61, 50, 3, fg)
        d.fillRoundRect(59, 43, 7, 10, 2, fg); d.drawRect(65, 45, 4, 5, fg)
        for i, x in enumerate((60, 64)):
            for y in range(31, 41):
                d.drawPixel(x + ((y // 3 + i + f) % 2), y, fg)
    elif act == "reading":  # open book over the drive bays, a page turning
        d.fillRect(19, 49, 33, 14, bg)
        d.drawRect(19, 49, 17, 14, fg); d.drawRect(35, 49, 17, 14, fg)
        for y in (53, 56, 59):
            d.drawFastHLine(22, y, 11, fg); d.drawFastHLine(38, y, 11, fg)
        if f:
            d.fillTriangle(35, 49, 35, 62, 43, 46, bg); d.drawLine(35, 49, 43, 46, fg); d.drawLine(43, 46, 35, 62, fg)
    elif act == "music":  # headphones, notes floating up
        for r in (21, 22):
            d.drawCircleHelper(35, 23, r, 1 | 2, fg)
        d.fillRoundRect(8, 24, 6, 14, 2, fg); d.fillRoundRect(56, 24, 6, 14, 2, fg)
        note(d, 62, 18 - 6 * f, fg); note(d, 4, 12 + 6 * f, fg)
    elif act == "juggle":  # bits: 1 = full, 0 = hollow
        thick(d, 12, 40, 5, 22, 3, fg); thick(d, 58, 40, 65, 22, 3, fg)
        balls = ((10, 12), (35, 3), (60, 12)) if f else ((20, 5), (35, 12), (50, 5))
        for i, (x, y) in enumerate(balls):
            d.fillCircle(x, y, 3, fg)
            if i == 1: d.fillCircle(x, y, 1, bg)
    elif act == "workout":  # dumbbell over the head
        y = 5 if f else 11
        thick(d, 12, 40, 9, y, 3, fg); thick(d, 58, 40, 61, y, 3, fg)
        d.fillRect(4, y - 1, 62, 3, fg); d.fillRect(1, y - 5, 5, 11, fg); d.fillRect(64, y - 5, 5, 11, fg)
    elif act == "plant":  # a little plant on the left that grows a flower
        d.fillTriangle(0, 61, 10, 61, 8, 71, fg); d.fillTriangle(0, 61, 2, 71, 8, 71, fg)
        top = 40 if f else 50
        d.drawFastVLine(5, top, 61 - top, fg)
        d.fillCircle(3, top + 6, 2, fg); d.fillCircle(7, top + 9, 2, fg)
        if f:
            d.fillCircle(5, top - 2, 4, fg); d.fillCircle(5, top - 2, 1, bg)
        else: d.fillCircle(5, top, 2, fg)
    elif act == "snack":  # cookie, bite taken on the second frame
        thick(d, 57, 52, 60, 46, 3, fg)
        d.fillCircle(62, 41, 6, fg)
        for x, y in ((60, 39), (64, 43), (62, 37)): d.drawPixel(x, y, bg)
        if f:
            d.fillCircle(57, 37, 3, bg)
            for x, y in ((60, 56), (63, 60), (58, 63)): d.drawPixel(x, y, fg)
    elif act == "stars":  # twinkling stars above
        pts = ((5, 7), (21, 4), (50, 5), (63, 15), (5, 42), (63, 32))
        for i, (x, y) in enumerate(pts):
            sparkle(d, x, y, 3 if (i + f) % 2 else 1, fg)
    elif act == "wink":  # sparkle by the eye
        sparkle(d, 62, 20, 5 if f else 2, fg)
        sparkle(d, 66, 30, 1 if f else 2, fg)


def drawScreen(d, p, stale=False, eyesShut=False, frame=1):
    mood = "gone" if stale else field(p, "MOOD")
    dark = stale or field(p, "DARK") == "1"
    fg = WHITE if dark else BLACK
    d.fillScreen(WHITE)
    if dark: d.fillRect(0, 0, d.width, 76, BLACK)

    drawPet(d, mood, field(p, "ACC"), "" if stale else field(p, "HAT"), eyesShut, dark,
            "" if stale else field(p, "DO"), frame)
    fitText(d, 70, 30, 178, "No data" if stale else field(p, "T1"), TITLE, fg)
    fitText(d, 70, 50, 178, "Last update " + field(p, "TIME") if stale else field(p, "T2"), SUB, fg)
    fitText(d, 70, 67, 178, "SERVER OR SCRIPT DOWN?" if stale else field(p, "T3"), SMALL, fg)
    if not dark: d.drawFastHLine(6, 77, d.width - 12, BLACK)

    cw = d.width // 4
    for i in range(4):
        c = field(p, f"C{i + 1}")
        bar = c.find("|")
        cx = i * cw + cw // 2
        if i: d.drawFastVLine(i * cw, 82, 26, BLACK)
        fitText(d, cx, 87, cw - 4, c[:bar] if bar >= 0 else c, SMALL, BLACK, 1)
        fitText(d, cx, 106, cw - 6, c[bar + 1:], VALUE, BLACK, 1)
    if stale: hatch(d, 0, 90, d.width, 20, 3, WHITE)

    left = "UP " + field(p, "UP")
    fitText(d, 3, 118, 60, left, SMALL, BLACK)
    x = 3 + textW(THUMB, left) + 8
    fitText(d, x, 118, 40, "BACKUPS", SMALL, BLACK)
    x += textW(THUMB, "BACKUPS") + 7
    for s in field(p, "STREAK"):
        if s == "1": d.fillCircle(x, 115, 3, BLACK)
        elif s == "0":
            d.drawLine(x - 3, 112, x + 3, 118, BLACK); d.drawLine(x - 3, 118, x + 3, 112, BLACK)
        else: d.drawCircle(x, 115, 3, BLACK)
        x += 9
    right = "STALE" if stale else field(p, "APPS") + " APPS  " + field(p, "TIME")
    fitText(d, d.width - 3, 118, d.width - x - 6, right, SMALL, BLACK, 2)


SAMPLE = """MOOD=happy
DARK=0
T1=All good
T2=Backups OK, 8h ago
T3=MAIN 54% 39C   OUT 12C CLOUDY
C1=CPU|23%
C2=CPU TEMP|47C
C3=RAM|38%
C4=CACHE|53%
UP=16D 4H
APPS=14/16
STREAK=11101111
ACC=
TIME=14:05"""

if __name__ == "__main__":
    args = sys.argv[1:]
    stale = "--stale" in args
    args = [a for a in args if a != "--stale"]
    p = Path(args[0]).read_text() if args and args[0] != "-" else SAMPLE
    d = Display()
    drawScreen(d, p, stale)
    out = args[1] if len(args) > 1 else "dashboard_preview.png"
    d.png(out)
    print("wrote", out)
