"""Sprint 10: the ProjectFlow AI Windows icon (launcher, installer, shortcuts) rendered from the brand mark geometry
(project_flow/web/static/brand-mark.svg) with the standard library only — deterministic output, no image libraries.

    python tools/make_icon.py packaging/windows/projectflow.ico
"""
from __future__ import annotations

import math
import struct
import sys
import zlib
from pathlib import Path

NAVY, EDGE, WHITE, BLUE, GREEN = (0x18, 0x2B, 0x46), (0x45, 0x63, 0x86), (0xF3, 0xF7, 0xFC), (0x64, 0x7F, 0xFF), (0x19, 0xA8, 0x8A)


def bezier(p0, p1, p2, p3, n=24):
    out = []
    for i in range(n + 1):
        t = i / n
        a, b, c, d = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t ** 2, t ** 3
        out.append((a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0], a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1]))
    return out


# brand-mark.svg (viewBox 0 0 64 64): the three flow strokes and the arrow head as polylines
STROKES = [
    [(17, 32), (24, 32)] + bezier((24, 32), (31, 32), (32, 18), (40, 18))[1:] + [(43, 18)],
    bezier((24, 32), (31, 32), (32, 46), (40, 46)) + [(43, 46)],
    [(24, 32), (49, 32)], [(42, 25), (49, 32), (42, 39)],
]
SEGMENTS = [(a, b) for line in STROKES for a, b in zip(line, line[1:])]
CIRCLES = [((15, 32), 4.5, NAVY, 3.0), ((44, 18), 5.0, BLUE, 2.0), ((44, 46), 5.0, GREEN, 2.0)]


def seg_dist(px, py, a, b):
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy or 1)))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def in_rounded(px, py, x0, y0, x1, y1, r):
    cx, cy = min(max(px, x0 + r), x1 - r), min(max(py, y0 + r), y1 - r)
    return math.hypot(px - cx, py - cy) <= r


def color_at(x, y):
    """Colour of one sample point in viewBox units (None = transparent)."""
    if not in_rounded(x, y, 0, 0, 64, 64, 16):
        return None
    c = NAVY if in_rounded(x, y, 2, 2, 62, 62, 14) else EDGE
    if any(seg_dist(x, y, a, b) <= 1.8 for a, b in SEGMENTS):
        c = WHITE
    for (cx, cy), r, fill, w in CIRCLES:
        d = math.hypot(x - cx, y - cy)
        if d <= r - w / 2:
            c = fill
        elif d <= r + w / 2:
            c = WHITE
    return c


def render(size: int, ss: int = 3) -> list[list[tuple[int, int, int, int]]]:
    rows = []
    for j in range(size):
        row = []
        for i in range(size):
            acc, n = [0, 0, 0], 0
            for sj in range(ss):
                for si in range(ss):
                    c = color_at((i + (si + 0.5) / ss) * 64 / size, (j + (sj + 0.5) / ss) * 64 / size)
                    if c:
                        acc = [acc[k] + c[k] for k in range(3)]
                        n += 1
            row.append((acc[0] // n, acc[1] // n, acc[2] // n, round(255 * n / (ss * ss))) if n else (0, 0, 0, 0))
        rows.append(row)
    return rows


def png(rows) -> bytes:
    size = len(rows)
    raw = b''.join(b'\0' + bytes(v for px in row for v in px) for row in rows)
    chunk = lambda t, d: struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xFFFFFFFF)  # noqa: E731
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', size, size, 8, 6, 0, 0, 0)) + \
        chunk(b'IDAT', zlib.compress(raw, 9)) + chunk(b'IEND', b'')


def dib(rows) -> bytes:
    size = len(rows)
    header = struct.pack('<IiiHHIIiiII', 40, size, size * 2, 1, 32, 0, 0, 0, 0, 0, 0)
    pixels = b''.join(bytes((b, g, r, a)) for row in reversed(rows) for (r, g, b, a) in row)
    stride = ((size + 31) // 32) * 4
    mask = b''.join(bytes(stride) for _ in range(size))  # the alpha channel decides; the AND mask stays zero
    return header + pixels + mask


def ico(sizes=(16, 24, 32, 48, 256)) -> bytes:
    images = [(s, png(render(s)) if s >= 256 else dib(render(s))) for s in sizes]
    out = struct.pack('<HHH', 0, 1, len(images))
    offset = 6 + 16 * len(images)
    for s, data in images:
        out += struct.pack('<BBBBHHII', s % 256, s % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    return out + b''.join(d for _, d in images)


if __name__ == '__main__':
    target = Path(sys.argv[1] if len(sys.argv) > 1 else 'packaging/windows/projectflow.ico')
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(ico())
    print(f'{target} ({target.stat().st_size} B)')
