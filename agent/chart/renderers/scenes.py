"""Scene figures: contrast, cases and share.

The lead figure of a post. Where steps, scorecard and paths lay out the argument, these
carry one idea to someone who will never open the post, through something they already
know: a house key and a hotel card, burnt toast and a house fire, 25 doors. They follow the
figures drawn by hand on 2026-12-20 and share the explainer rules: 480 units wide, one
thing marked, meaning never by colour alone, and text that does not fit is refused.
"""

import re

from .explainer import (
    X0,
    X1,
    ExplainerSpecError,
    _cells,
    _head,
    _mark,
    _marked,
    _one_mark,
    _page,
    _rect,
    _split_named,
    _stroke,
    _text,
    _wrap,
)
from .icons import SCENE_ICONS, draw_icon
from .metrics import text_width


def _icon(name, where):
    name = name.strip().lower()
    if name not in SCENE_ICONS:
        raise ExplainerSpecError(f"{where}: unknown icon '{name}' (use {', '.join(SCENE_ICONS)})")
    return name


def _rows(fields, kind, low, high):
    """Returns (title, [(cells, marked)], named fields)."""
    rows, named = _split_named(fields[1:], ("close", "note"))
    rows = [_marked(r) for r in rows]
    if not low <= len(rows) <= high:
        raise ExplainerSpecError(f"a {kind} figure needs {low} to {high} parts, got {len(rows)}")
    _one_mark(rows, kind)
    return fields[0], [(_cells(r), hot) for r, hot in rows], named


def _no_orphan(lines):
    """Never leave a word of three letters or fewer alone on the last line."""
    if len(lines) > 1 and len(lines[-1]) <= 3 and " " in lines[-2]:
        head, _, tail = lines[-2].rpartition(" ")
        lines = [*lines[:-2], head, f"{tail} {lines[-1]}"]
    return lines


def _close(out, y, named):
    """The line a reader repeats to someone else: bold, with an optional plain line under it."""
    if not named.get("close"):
        return y
    cells = _cells(named["close"])
    y += 32
    for ln in _wrap(cells[0], X1 - X0, 15.5, "bold", 3, "the closing line"):
        out.append(_text(X0, y, ln, 15.5, 700))
        y += 21
    if len(cells) > 1 and cells[1]:
        for ln in _wrap(cells[1], X1 - X0, 13.5, "regular", 2, "the closing detail"):
            out.append(_text(X0, y, ln, 13.5))
            y += 18
    return y - 19


def render_contrast_diagram(fields):
    """contrast | Title | icon;Name;What it stands for;point;point | *icon;Name;...;point;point | close: line;detail"""
    title, rows, named = _rows(fields, "contrast", 2, 2)
    out, top = _head(title)
    panels, w = [], 206
    for i, (cells, _) in enumerate(rows):
        where = f"side {i + 1}"
        if not 4 <= len(cells) <= 7:
            raise ExplainerSpecError(f"contrast {where} needs 'icon;Name;what it stands for;1 to 4 points', got {len(cells)} cells")
        panels.append((_icon(cells[0], where), _wrap(cells[1], 172, 16, "bold", 2, f"{where}'s name"),
                       _wrap(cells[2], 172, 13.5, "regular", 3, f"{where}'s meaning") if cells[2] else [],
                       [_no_orphan(_wrap(c, 158, 13, "regular", 3, f"{where}'s point")) for c in cells[3:] if c]))
    # Both sides share the depth of the taller name and meaning, so their points line up.
    names, means = (max(len(p[k]) for p in panels) for k in (1, 2))
    h = 112 + names * 20 + means * 17 + 12 + max(sum(len(pt) * 16 + 5 for pt in p[3]) for p in panels) + 8
    for i, ((icon, name, mean, points), (_, hot)) in enumerate(zip(panels, rows, strict=True)):
        x = X0 + i * (X1 - X0 - w)
        out += ([_rect(x, top, w, h, "s2m"), _rect(x, top, 4, h, "c0")] if hot else [_rect(x, top, w, h, "card", 8)])
        out.append(draw_icon(icon, x + w / 2, top + 52, 1.15))
        y = top + 116
        for j, ln in enumerate(name):
            out.append(_text(x + 18, y + j * 20, ln, 16, 700))
        y += names * 20
        for j, ln in enumerate(mean):
            out.append(_text(x + 18, y + j * 17, ln, 13.5, 400, "subtext"))
        y += means * 17 + 12
        for pt in points:
            out.append(f'<circle cx="{x + 21}" cy="{y - 4.5}" r="3.2" fill="var(--{"c0" if hot else "subtext"})"/>')
            for ln in pt:
                out.append(_text(x + 32, y, ln, 13))
                y += 16
            y += 5
    return _page(out, _close(out, top + h, named), named.get("note", ""))


def render_cases_diagram(fields):
    """cases | Title | icon;Name;What it is;What to do | *icon;... | close: line;detail"""
    title, rows, named = _rows(fields, "cases", 2, 4)
    out, y = _head(title)
    for i, (cells, hot) in enumerate(rows):
        where = f"case {i + 1}"
        if len(cells) not in (3, 4):
            raise ExplainerSpecError(f"{where} needs 'icon;Name;what it is;what to do', got {len(cells)} cells")
        icon = _icon(cells[0], where)
        name = _wrap(cells[1], 300, 16, "bold", 2, f"{where}'s name")
        what = _wrap(cells[2], 300, 13.5, "regular", 3, f"{where}'s detail") if cells[2] else []
        todo = _wrap(cells[3], 272, 14.5, "bold", 2, f"{where}'s response") if len(cells) == 4 and cells[3] else []
        block = len(name) * 20 + len(what) * 18 + (len(todo) * 19 + 7 if todo else 0)
        h = max(94, block + 28)
        out += _mark(y, h) if hot else [_rect(X0, y, X1 - X0, h, "card", 8)]
        out.append(draw_icon(icon, 80, y + h / 2))
        ty = y + (h - block) / 2 + 15
        for ln in name:
            out.append(_text(138, ty, ln, 16, 700))
            ty += 20
        for ln in what:
            out.append(_text(138, ty, ln, 13.5, 400, "subtext"))
            ty += 18
        if todo:
            ty += 7
            out.append(f'<path d="M139 {ty - 5} h17 m-5 -5 l5 5 l-5 5" {_stroke("c0", 2.2)}/>')
            for ln in todo:
                out.append(_text(166, ty, ln, 14.5, 700, "c0"))
                ty += 19
        y += h + 12
    return _page(out, _close(out, y - 12, named), named.get("note", ""))


def share_units(value):
    """'25/30' or '31.7%' as (filled, total) shapes to draw.

    A percentage uses the set of shapes closest to the real figure, within one point (96% is
    24 of 25), so the picture never says something the number does not."""
    m = re.fullmatch(r"\s*(\d+)\s*/\s*(\d+)\s*", value)
    if m:
        n, total = int(m.group(1)), int(m.group(2))
        if not 2 <= total <= 50 or n > total:
            raise ExplainerSpecError(f"a share of '{value}' cannot be drawn (use up to 50 in total)")
        return n, total
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*%\s*", value)
    if not m or float(m.group(1)) > 100:
        raise ExplainerSpecError(f"a share must look like '25/30' or '31.7%', got '{value}'")
    pct = float(m.group(1))
    best = min((round(abs(round(pct * t / 100) * 100 / t - pct), 6), t) for t in (10, 20, 25, 50))
    n, total = round(pct * best[1] / 100), best[1]
    if best[0] <= 1 and (n > 0) == (pct > 0) and (n < total) == (pct < 100):
        return n, total
    raise ExplainerSpecError(f"{value} is too close to none or all to draw as shapes")


def render_share_diagram(fields):
    """share | Title | icon;Name;25/30;what the filled ones are | *icon;Name;96%;... | close: line;detail"""
    title, rows, named = _rows(fields, "share", 1, 3)
    out, y = _head(title)
    for i, (cells, hot) in enumerate(rows):
        where = f"share {i + 1}"
        if len(cells) != 4:
            raise ExplainerSpecError(f"{where} needs 'icon;Name;25/30 or 96%;what the filled ones are', got {len(cells)} cells")
        icon, (n, total) = _icon(cells[0], where), share_units(cells[2])
        name = _wrap(cells[1], 300, 16, "bold", 2, f"{where}'s name")
        extra = (len(name) - 1) * 20
        value = re.sub(r"\s", "", cells[2]).replace("/", " of ")
        value_w = round(text_width(value, 16, "bold"))
        means = _wrap(cells[3], 300 - value_w - 8, 13.5, "regular", 2, f"{where}'s meaning")
        per = 10 if total % 10 == 0 or total > 25 else (total if total <= 10 else -(-total // 2) if total <= 20 else 9)
        lines = -(-total // per)
        h = 46 + extra + lines * 28 + 12 + len(means) * 18
        out += _mark(y, h) if hot else [_rect(X0, y, X1 - X0, h, "card", 8)]
        out.append(draw_icon(icon, 80, y + h / 2))
        out += [_text(138, y + 30 + j * 20, ln, 16, 700) for j, ln in enumerate(name)]
        for k in range(total):
            ux, uy = 138 + (k % per) * 30, y + 44 + extra + (k // per) * 28
            if k < n:
                out.append(_rect(ux, uy, 22, 22, "c0", 5))
            else:
                out.append(f'<rect x="{ux + 1}" y="{uy + 1}" width="20" height="20" rx="4" {_stroke("subtext", 1.8)}/>')
        ty = y + 44 + extra + lines * 28 + 16
        out.append(_text(138, ty, value, 16, 700, "c0"))
        for ln in means:
            out.append(_text(146 + value_w, ty, ln, 13.5))
            ty += 18
        y += h + 12
    return _page(out, _close(out, y - 12, named), named.get("note", ""))


def _end(text):
    return text if text[-1:] in "?!" else text.rstrip(".") + "."


def scene_alt_text(kind, fields, takeaway=""):
    """Every word a sighted reader gets, one sentence per part."""
    rows, named = _split_named(fields[1:], ("close", "note"))
    out = [_end(fields[0])]
    if takeaway:
        out.append(_end(takeaway))
    for raw in rows:
        c = _cells(_marked(raw)[0])[1:]
        if kind == "share" and len(c) > 1:
            c = [c[0], " ".join([re.sub(r"\s", "", c[1]).replace("/", " of "), *c[2:]])]
        out.append(f"{c[0].rstrip('.')}: " + " ".join(_end(p) for p in c[1:] if p))
    if named.get("close"):
        out.append(" ".join(_end(p) for p in _cells(named["close"]) if p))
    return " ".join(out).replace("[", "(").replace("]", ")")
