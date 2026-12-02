"""Sprint 11: server-side chart geometry for the statistics page (rendered as inline SVG by templates/_charts.html).

No chart library, no CDN, no inline styles (CSP): colours come from CSS classes `tone-<status>` bound to the status
tokens of the design system (light and dark mode); every mark has a tooltip (<title>) and a link to its records; every
chart has a table view. Marks are thin, stacked segments are separated by a 2 px gap, one axis only."""
from __future__ import annotations

from datetime import date


def hbars(rows: list[tuple[str, dict, str]], series: list[tuple[str, str, str]], href, width: int = 520,
          label_w: int = 150, row_h: int = 18, gap: int = 9) -> dict:
    """rows: (label, {series key: value}, drill-down value); series: (key, label, tone); href(row value, series key)."""
    plot = width - label_w - 44
    top = max((sum(v.get(k, 0) for k, _, _ in series) for _, v, _ in rows), default=0) or 1
    out = []
    for i, (label, values, value) in enumerate(rows):
        y, x, segs = i * (row_h + gap), float(label_w), []
        total = sum(values.get(k, 0) for k, _, _ in series)
        for key, name, tone in series:
            n = values.get(key, 0)
            if not n:
                continue
            w = plot * n / top
            segs.append({'x': round(x, 1), 'w': round(max(w - 2, 1.5), 1), 'tone': tone, 'n': n, 'title': f'{label} · {name}: {n}',
                         'href': href(value, key)})
            x += w
        cells = [{'n': values.get(k, 0), 'href': href(value, k) if values.get(k, 0) else ''} for k, _, _ in series]
        out.append({'y': y, 'label': label if len(label) <= 26 else label[:25] + '…', 'full': label, 'total': total, 'end': round(x + 6, 1),
                    'segments': segs, 'cells': cells, 'href': href(value, '')})
    return {'width': width, 'height': max(len(rows) * (row_h + gap) - gap, row_h), 'row_h': row_h, 'label_w': label_w, 'rows': out,
            'series': [{'key': k, 'label': n, 'tone': t} for k, n, t in series], 'text_y': row_h // 2 + 4}


def line(points: list[tuple[str, int]], width: int = 520, height: int = 170) -> dict:
    """One series over time (dates as ISO text). Only the given points are drawn — no interpolation beyond them."""
    left, right, top_pad, bottom = 36, 12, 12, 26
    if len(points) < 2:
        return {'points': [], 'width': width, 'height': height}
    first, last = date.fromisoformat(points[0][0]), date.fromisoformat(points[-1][0])
    span = max((last - first).days, 1)
    top = max(n for _, n in points) or 1
    plot_w, plot_h = width - left - right, height - top_pad - bottom
    xy = []
    for d, n in points:
        x = left + plot_w * (date.fromisoformat(d) - first).days / span
        y = top_pad + plot_h * (1 - n / top)
        xy.append({'x': round(x, 1), 'y': round(y, 1), 'date': d, 'n': n})
    ticks = sorted({0, top // 2, top})
    return {'width': width, 'height': height, 'points': xy, 'path': 'M' + ' L'.join(f"{p['x']},{p['y']}" for p in xy),
            'yticks': [{'v': v, 'y': round(top_pad + plot_h * (1 - v / top), 1)} for v in ticks], 'left': left, 'right': width - right,
            'base': top_pad + plot_h, 'first': points[0][0], 'last': points[-1][0]}
