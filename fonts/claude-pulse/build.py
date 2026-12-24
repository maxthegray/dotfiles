# Builds ClaudePulse.ttf: the Claude logo (Simple Icons, CC0) with its rays stretching in and out,
# one frame per character from U+E110, sized for a tmux tab in Hack Nerd Font.
import math, re, sys
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.recordingPen import RecordingPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.svgLib.path import parse_path

FRAMES, FIRST = 12, 0xE110
CELL, ASCENT, DESCENT = 602, 928, 236       # Hack Nerd Font's, per 1000
SIZE, MIDDLE = 900, 345                      # wider than a cell; the tab has a space on both sides
CORE, SHORT, STAGGER = 3.6, 0.38, 0.13       # radius that stays put, shortest ray, how out of step rays are

pen = RecordingPen(); parse_path(re.search(r' d="([^"]+)"', open("claude.svg").read())[1], pen)
contours, at = [], None
for op, pts in pen.value:
    if op == "moveTo": contours.append([pts[0]]); at = pts[0]
    elif op == "lineTo": contours[-1].append(pts[0]); at = pts[0]
    elif op == "curveTo":
        a, b, c, d = at, *pts
        for i in range(1, 7):
            t = i / 6; u = 1 - t
            contours[-1].append(tuple(u**3*a[k] + 3*u*u*t*b[k] + 3*u*t*t*c[k] + t**3*d[k] for k in (0, 1)))
        at = d
polar = [[(math.hypot(x-12, 12-y), math.atan2(12-y, x-12)) for x, y in c] for c in contours]
outline = sorted((a, r) for c in polar for r, a in c)
rays = []                                    # a ray's tip is the farthest point within 12 degrees
for a, r in outline:
    if r > 7 and all(r >= r2 for a2, r2 in outline if abs((a-a2+math.pi) % (2*math.pi) - math.pi) < math.radians(12)):
        if not rays or a - rays[-1] > 0.1: rays.append(a)
print(len(contours), "contours", sum(map(len, contours)), "points", len(rays), "rays", file=sys.stderr)

def glyph(frame):
    p = TTGlyphPen(None)
    for c in polar:
        out = []
        for r, a in c:
            ray = min(range(len(rays)), key=lambda i: abs((a-rays[i]+math.pi) % (2*math.pi) - math.pi))
            phase = frame/FRAMES - STAGGER * math.sin(ray * 2.4)
            stretch = SHORT + (1-SHORT) * (0.5 + 0.5*math.cos(2*math.pi*phase))
            r = r if r < CORE else CORE + (r-CORE)*stretch
            out.append((round(CELL/2 + r*math.cos(a)*SIZE/24), round(MIDDLE + r*math.sin(a)*SIZE/24)))
        p.moveTo(out[0]); [p.lineTo(q) for q in out[1:]]; p.closePath()
    return p.glyph()

names = [f"pulse{i}" for i in range(FRAMES)]
fb = FontBuilder(1000, isTTF=True); fb.setupGlyphOrder([".notdef", *names])
fb.setupCharacterMap({FIRST+i: n for i, n in enumerate(names)})
empty = TTGlyphPen(None).glyph(); glyphs = {".notdef": empty, **{n: glyph(i) for i, n in enumerate(names)}}
fb.setupGlyf(glyphs); fb.setupHorizontalMetrics({n: (CELL, getattr(glyphs[n], "xMin", 0) or 0) for n in glyphs})
fb.setupHorizontalHeader(ascent=ASCENT, descent=-DESCENT)
fb.setupNameTable({"familyName": "Claude Pulse", "styleName": "Regular", "psName": "ClaudePulse-Regular"})
fb.setupOS2(sTypoAscender=ASCENT, sTypoDescender=-DESCENT, usWinAscent=ASCENT, usWinDescent=DESCENT); fb.setupPost(isFixedPitch=1)
fb.save("ClaudePulse.ttf")
