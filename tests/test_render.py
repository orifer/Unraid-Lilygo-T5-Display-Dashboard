"""Checks the payload parser and that every mood renders inside the screen. Usage: python tests/test_render.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from render_dashboard import Display, drawScreen, field, fitText, textW, SAMPLE, TITLE, THUMB

p = "MOOD=happy\nT1=CPU=busy | 50%\r\nT10=wrong\nC1=CPU|23%"
assert field(p, "MOOD") == "happy"
assert field(p, "T1") == "CPU=busy | 50%"      # value keeps '=' and '|', \r trimmed
assert field(p, "T10") == "wrong" and field(p, "T2") == ""
assert field("T1=x", "1") == ""                  # keys match whole, not by substring

d = Display()
fitText(d, 0, 30, 100, "A very long title that cannot possibly fit", TITLE, 1)
assert d.cx <= 100, d.cx                         # truncated text ends inside maxW
assert textW(THUMB, "") == 0

for mood in ("happy", "warn", "panic", "busy", "sleep", "hurt", "popcorn", "wave", "unknown"):
    for acc in ("", "umbrella,frost,shades", "glasses,medal"):
        drawScreen(Display(), SAMPLE.replace("MOOD=happy", "MOOD=" + mood).replace("ACC=", "ACC=" + acc))
drawScreen(Display(), SAMPLE, stale=True)
drawScreen(Display(), "")                        # empty payload must not crash
print("all render tests passed")
