"""Render the e-paper dashboard to a PNG on the PC, using the real Adafruit GFX font data
and the same cursor/glyph rules as Adafruit_GFX.cpp. drawStats() below is a line-by-line
transcription of the sketch. Usage: python render_dashboard.py [out.png]"""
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


MonoBold9 = load_font("FreeMonoBold9pt7b")
SansBold12 = load_font("FreeSansBold12pt7b")
Mono9 = load_font("FreeMono9pt7b")


def parseStat(text, key):  # String::toInt -> leading integer part
    i = text.find(key)
    if i == -1:
        return 0
    end = text.find(";", i + len(key) + 1)
    m = re.match(r"\s*-?\d+", text[i + len(key) + 1:end if end != -1 else None])
    return int(m.group()) if m else 0


def parseUptime(text):
    i = text.find("UPTIME=")
    if i == -1:
        return ""
    end = text.find(";", i + 7)
    return text[i + 7:end if end != -1 else None]


def drawLabelAndBar(d, x, y, label, percent, barWidth, capacity):
    d.setCursor(x, y); d.setFont(Mono9); d.print(label); d.setFont(None)
    filled = int(percent / 100.0 * barWidth)
    d.drawRect(x, y + 8, barWidth, 8); d.fillRect(x, y + 8, filled, 8)
    d.setFont(None); d.setCursor(x + barWidth - 28, y); d.print(capacity)


def drawStats(d, text):
    cpu, ram, temp = parseStat(text, "CPU"), parseStat(text, "RAM"), parseStat(text, "TEMP")
    diskCache, disk01, disk02 = parseStat(text, "CACHE"), parseStat(text, "DISK01"), parseStat(text, "DISK02")
    uptime = parseUptime(text)
    leftX, rightX, barWidth = 8, d.width // 2 + 5, 110

    d.drawLine(55, 10, 55, 62); d.drawLine(8, 62, 115, 62)
    d.setFont(MonoBold9); d.setCursor(leftX, 20); d.print("CPU")
    d.setCursor(leftX + 60, 20); d.print("TEMP")
    d.setCursor(leftX + 5, 50); d.setFont(SansBold12); d.print(cpu)
    d.setCursor(leftX + 33, 50); d.setFont(None); d.print("%")
    d.setCursor(75, 44); d.setFont(SansBold12); d.print(temp)
    d.setCursor(103, 50); d.setFont(None); d.print("C")
    d.setCursor(leftX, 75); d.setFont(MonoBold9); d.print("RAM"); d.setFont(None)
    filled = int(ram / 100.0 * barWidth)
    d.drawRect(leftX, 85, barWidth, 16); d.fillRect(leftX, 85, filled, 16)
    d.setFont(None); d.setCursor(88, 76); d.print("64 GB")
    drawLabelAndBar(d, rightX, 15, "CACHE", diskCache, barWidth, "1 TB")
    drawLabelAndBar(d, rightX, 50, "DISK01", disk01, barWidth, "8 TB")
    drawLabelAndBar(d, rightX, 85, "DISK02", disk02, barWidth, "18 TB")
    d.setCursor(leftX, d.height - 10); d.print(uptime)


if __name__ == "__main__":
    # Same format script.sh sends (awk prints floats; toInt keeps the integer part)
    sample = "CPU=12.4;RAM=37.8;TEMP=45;CACHE=23;DISK01=67;DISK02=41;UPTIME=up 2 weeks, 3 days, 4 hours, 12 minutes"
    d = Display()
    drawStats(d, sample)
    out = sys.argv[1] if len(sys.argv) > 1 else "dashboard_preview.png"
    d.png(out)
    print("wrote", out)
