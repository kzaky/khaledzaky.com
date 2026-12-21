"""Explainer figures: steps, scorecard and paths.

The older diagram types draw a shape (layers, circles, a pipeline). These three draw an
argument a reader can follow without the post: what happened in order and where it went
wrong (steps), which options passed which tests (scorecard), and who arrives by which
route and what the other side sees (paths). They come from the figures made by hand for
the customer-agent post (e01c254, 92794ce on 2026-12-19).

Rules they share:
  - 480 units wide, so on a 375px phone the text is about 1.5 times the size it would be
    on the 700-unit canvas the other types use. No text is smaller than MIN_FONT.
  - One thing is marked, with '*' at the start of its field: pale tint and blue bar.
  - Meaning is never carried by colour alone: every tick, cross and icon has words.
  - Text that does not fit raises ExplainerSpecError with a reason the reviewer can act
    on. Nothing is cut short with an ellipsis, because a truncated claim is a wrong one.
"""

import os
import re

from .metrics import text_width
from .theme import FONT_FAMILY, FONT_FAMILY_TITLE, _dark_mode_style, _escape_xml, scope_svg

W = 480
X0, X1 = 24, 456
MIN_FONT = 12
MAX_WIDTH_PX = 520
# Every explainer and scene signs itself, so a reposted image still says where it is from.
SIGNATURE = os.environ.get("FIGURE_SIGNATURE", "khaledzaky.com")


class ExplainerSpecError(ValueError):
    """The spec cannot be drawn well. The message goes to the reviewer."""


def _wrap(text, width, size, kind, max_lines, what):
    """Wrap to the real letter widths. Raises when the text needs more than max_lines."""
    lines, cur = [], ""
    for word in text.split():
        if text_width(word, size, kind) > width:
            raise ExplainerSpecError(f"{what} has a word too long for the figure: '{word}'")
        trial = f"{cur} {word}".strip()
        if text_width(trial, size, kind) <= width:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    if not lines:
        raise ExplainerSpecError(f"{what} is empty")
    if len(lines) > max_lines:
        room = int(len(text) * width * max_lines / text_width(text, size, kind))
        raise ExplainerSpecError(
            f"{what} is too long ({len(text)} characters, room for about {room}): '{text[:60]}'")
    return lines


def _fits(text, width, size, kind, what):
    return _wrap(text, width, size, kind, 1, what)[0]


def _text(x, y, s, size=13.5, weight=400, fill="text", anchor="start", family=None):
    fam = f' font-family="{family}"' if family else ""
    return (f'<text x="{x}" y="{y}" text-anchor="{anchor}" fill="var(--{fill})" font-size="{size}" '
            f'font-weight="{weight}"{fam}>{_escape_xml(s)}</text>')


def _rect(x, y, w, h, fill, rx=0):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="var(--{fill})"' + (f' rx="{rx}"' if rx else "") + "/>"


def _stroke(colour, width=2):
    return (f'fill="none" stroke="var(--{colour})" stroke-width="{width}" '
            'stroke-linecap="round" stroke-linejoin="round"')


def _mark(y, h):
    """The house blockquote motif: pale tint and a 4px bar, for the one thing to notice."""
    return [_rect(X0, y, X1 - X0, h, "s2m"), _rect(X0, y, 4, h, "c0")]


def _marked(field):
    return (field[1:].strip(), True) if field.startswith("*") else (field, False)


def _cells(field):
    return [c.strip() for c in field.split(";")]


def _split_named(fields, names):
    """Pull 'name: value' fields out of the list. Returns (rest, {name: value})."""
    rest, named = [], {}
    for f in fields:
        key, sep, value = f.partition(":")
        if sep and key.strip().lower() in names:
            named[key.strip().lower()] = value.strip()
        elif f:
            rest.append(f)
    return rest, named


def _one_mark(rows, kind):
    if sum(m for _, m in rows) > 1:
        raise ExplainerSpecError(f"a {kind} figure can mark only one thing with '*'")


def _head(title):
    """Title band. Returns (svg parts, y where the body starts). Coordinates are absolute
    throughout, because scripts/check-svg.mjs measures text without following transforms."""
    lines = _wrap(title, X1 - X0, 21, "title", 2, "the title")
    # Two short sentences read better one to a line than broken mid-sentence.
    halves = re.split(r"(?<=[.?!])\s+", title.strip())
    if len(halves) == 2 and all(text_width(s, 21, "title") <= X1 - X0 for s in halves):
        lines = halves
    out = [_text(X0, 36 + i * 27, ln, 21, 700, family=FONT_FAMILY_TITLE) for i, ln in enumerate(lines)]
    rule = 36 + (len(lines) - 1) * 27 + 15
    out.append(f'<line x1="{X0}" y1="{rule}" x2="{X1}" y2="{rule}" stroke="var(--c0)" stroke-width="2" opacity="0.35"/>')
    return out, rule + 16


def _page(parts, bottom, note):
    y = bottom + 24
    lines = _wrap(note, X1 - X0, MIN_FONT, "regular", 3, "the note") if note else []
    for ln in lines:
        parts.append(_text(X0, y, ln, MIN_FONT, 400, "subtext"))
        y += 16
    if SIGNATURE:
        # On the note's last line when there is room beside it, else on a line of its own.
        sign_w = text_width(SIGNATURE, 12.5, "bold") + 16
        if lines and text_width(lines[-1], MIN_FONT, "regular") <= X1 - X0 - sign_w:
            y -= 16
        parts.append(_text(X1, y, SIGNATURE, 12.5, 700, "c0", "end"))
        y += 14
    elif lines:
        y -= 4
    total = round(y)
    # --s2m is the mark's tint; in dark mode a deeper step keeps the text contrast up.
    style = (_dark_mode_style()
             .replace("  :root {", "  :root {\n    --s2m: #e0f2fe; display: block; "
                      f"width: min(100%, {MAX_WIDTH_PX}px); margin: 0 auto;", 1)
             .replace("  .dark svg {", "  .dark svg {\n    --s2m: #082f49;", 1))
    return scope_svg("\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {total}" font-family="{FONT_FAMILY}">', style,
        f'<rect width="{W}" height="{total}" fill="var(--bg)"/>', *parts, "</svg>"]))


def _tick(cx, cy, ok):
    if ok:
        return (f'<circle cx="{cx}" cy="{cy}" r="11" fill="var(--c0)"/>'
                f'<path d="M{cx - 5} {cy + .5} l3.6 3.8 l6.8 -8.3" {_stroke("on-accent", 2.4)}/>')
    return (f'<circle cx="{cx}" cy="{cy}" r="10" {_stroke("subtext")}/>'
            f'<path d="M{cx - 4} {cy - 4} l8 8 M{cx + 4} {cy - 4} l-8 8" {_stroke("subtext", 2.2)}/>')


# --- steps ---------------------------------------------------------------------------

def render_steps_diagram(fields):
    """steps | Title | Step;detail | *Weak step;detail;Label | fix: what closes it | note: scope"""
    title, (rows, named) = fields[0], _split_named(fields[1:], ("fix", "better", "note"))
    rows = [_marked(r) for r in rows]
    if not 2 <= len(rows) <= 6:
        raise ExplainerSpecError(f"a steps figure needs 2 to 6 steps, got {len(rows)}")
    _one_mark(rows, "steps")
    (out, y), gap = _head(title), 20
    for i, (row, hot) in enumerate(rows):
        cells = _cells(row)
        name, detail, label = cells[0], cells[1] if len(cells) > 1 else "", cells[2] if len(cells) > 2 else ""
        if label and not hot:
            raise ExplainerSpecError(f"step {i + 1} has a label but is not the marked step")
        room = 356
        if label:
            # The label is an extra: when it does not fit beside the name it is left out whole,
            # because losing it is better than losing the figure (4 of 5 on 2026-12-20).
            beside = room - text_width(label, 13, "bold") - 14
            try:
                n_lines = _wrap(name, beside, 16, "bold", 2, "") if beside >= 180 else []
            except ExplainerSpecError:
                n_lines = []
            label = label if n_lines else ""
        if not label:
            n_lines = _wrap(name, room, 16, "bold", 2, f"step {i + 1}")
        d_lines = _wrap(detail, 356, 13.5, "regular", 2, f"step {i + 1}'s detail") if detail else []
        h = 28 + len(n_lines) * 19 + len(d_lines) * 17
        out += _mark(y, h) if hot else [_rect(X0, y, X1 - X0, h, "card", 6)]
        mid = y + h // 2
        out.append(f'<circle cx="54" cy="{mid}" r="15" fill="var(--{"c0" if hot else "subtext"})"/>')
        out.append(_text(54, mid + 5, str(i + 1), 14.5, 700, "on-accent" if hot else "bg", "middle"))
        ty = y + 29
        if label:
            out.append(_text(X1 - 12, ty, label, 13, 700, "c0", "end"))
        for ln in n_lines:
            out.append(_text(82, ty, ln, 16, 700))
            ty += 19
        for ln in d_lines:
            out.append(_text(82, ty + 1, ln, 13.5, 400, "subtext"))
            ty += 17
        y += h
        if i < len(rows) - 1:
            out.append(f'<path d="M54 {y + 3} v10 m-4.5 -4.5 l4.5 5 l4.5 -5" {_stroke("subtext")}/>')
            y += gap
    for key, word in (("fix", "Fix"), ("better", "Better")):
        if named.get(key):
            y += 26
            for j, ln in enumerate(_wrap(named[key], 366, 13.5, "regular", 3, f"the {key} line")):
                if j:
                    y += 18
                elif word:
                    out.append(_text(X0, y, word, 13.5, 700, "c0"))
                out.append(_text(90, y, ln, 13.5))
    return _page(out, y, named.get("note", ""))


# --- scorecard -----------------------------------------------------------------------

def render_scorecard_diagram(fields):
    """scorecard | Title | cols: Flight;Email | Option;detail;yes:Booked;no:Changed | *Winner;... | note: scope"""
    title, (rows, named) = fields[0], _split_named(fields[1:], ("cols", "context", "note"))
    cols = [c for c in _cells(named.get("cols", "")) if c]
    if len(cols) not in (1, 2):
        raise ExplainerSpecError("a scorecard needs 'cols:' with one or two column names")
    rows = [_marked(r) for r in rows]
    if not 2 <= len(rows) <= 6:
        raise ExplainerSpecError(f"a scorecard needs 2 to 6 rows, got {len(rows)}")
    _one_mark(rows, "scorecard")
    centres = [404] if len(cols) == 1 else [314, 406]
    name_w = centres[0] - 46 - 36
    out, y = _head(title)
    if named.get("context"):
        for ln in _wrap(named["context"], X1 - X0, 13.5, "regular", 2, "the context line"):
            out.append(_text(X0, y + 10, ln, 13.5))
            y += 18
        y += 12
    heads = [_wrap(c, 88, 12.5, "bold", 2, f"the column name '{c}'") for c in cols]
    depth = max(len(h) for h in heads)
    for cx, h in zip(centres, heads, strict=True):
        for j, ln in enumerate(h):
            out.append(_text(cx, y + 10 + (depth - len(h) + j) * 15, ln, 12.5, 700, "subtext", "middle"))
    y += 8 + depth * 15
    for i, (row, hot) in enumerate(rows):
        cells = _cells(row)
        if len(cells) != 2 + len(cols):
            raise ExplainerSpecError(
                f"scorecard row {i + 1} needs a name, a detail and {len(cols)} result(s), got {len(cells)} cells")
        n_lines = _wrap(cells[0], name_w, 15, "bold", 2, f"row {i + 1}'s name")
        d_lines = _wrap(cells[1], name_w, 13.5, "regular", 3, f"row {i + 1}'s detail") if cells[1] else []
        block = len(n_lines) * 18 + len(d_lines) * 16
        h = max(68, block + 24)
        if hot:
            out += _mark(y, h)
        elif i < len(rows) - 1 and not rows[i + 1][1]:
            out.append(f'<line x1="{X0}" y1="{y + h}" x2="{X1}" y2="{y + h}" stroke="var(--border)" stroke-width="1"/>')
        ty = y + (h - block) / 2 + 13
        for ln in n_lines:
            out.append(_text(36, ty, ln, 15, 700))
            ty += 18
        for ln in d_lines:
            out.append(_text(36, ty, ln, 13.5, 400, "subtext"))
            ty += 16
        for cx, cell in zip(centres, cells[2:], strict=True):
            verdict, sep, word = cell.partition(":")
            verdict, word = verdict.strip().lower(), word.strip()
            if verdict not in ("yes", "no") or not sep or not word:
                raise ExplainerSpecError(f"scorecard row {i + 1}: a result must be 'yes:Word' or 'no:Word', got '{cell}'")
            _fits(word, 86, 12.5, "bold", f"scorecard row {i + 1}'s result")
            ok = verdict == "yes"
            out += [_tick(cx, y + h / 2 - 9, ok),
                    _text(cx, y + h / 2 + 19, word, 12.5, 700 if ok else 400, "text" if ok else "subtext", "middle")]
        y += h
    return _page(out, y, named.get("note", ""))


# --- paths ---------------------------------------------------------------------------

def _person(x, y, s=1.0, fill="text"):
    return (f'<g transform="translate({x} {y}) scale({s})"><circle cx="0" cy="-4" r="4" fill="var(--{fill})"/>'
            f'<path d="M-7 8 a7 7 0 0 1 14 0 z" fill="var(--{fill})"/></g>')


def _robot(x, y, s=1.0, fill="subtext", badge=""):
    out = [f'<line x1="0" y1="-30" x2="0" y2="-22" {_stroke(fill)}/><circle cx="0" cy="-32" r="3" fill="var(--c0)"/>',
           _rect(-17, -22, 34, 24, fill, 7),
           '<circle cx="-7" cy="-10" r="3.4" fill="var(--bg)"/><circle cx="7" cy="-10" r="3.4" fill="var(--bg)"/>',
           _rect(-20, 5, 40, 28, fill, 7)]
    if badge:
        out.append(_rect(-11, 9, 22, 20, "bg", 3))
        out.append(_person(0, 20, .8) if badge == "person" else f'<path d="M-5 19 l3.6 3.8 l7 -7.6" {_stroke("c0", 2.6)}/>')
    return f'<g transform="translate({x} {y}) scale({s})">{"".join(out)}</g>'


def _cloud(x, y):
    return f'<path d="M{x} {y} a5 5 0 0 1 0 -10 a7 7 0 0 1 13 -1 a5.5 5.5 0 0 1 0 11 z" fill="var(--subtext)"/>'


ICONS = {
    "robot": lambda x, y, s: _robot(x, y, s),
    "robot-as-person": lambda x, y, s: _robot(x, y, s, badge="person"),
    "robot-with-permission": lambda x, y, s: _robot(x, y, s, fill="c0", badge="own"),
    "person": lambda x, y, s: _person(x, y + 2, 1.7 * s),
    "person-in-cloud": lambda x, y, s: _person(x - 6, y + 2, 1.7 * s) + _cloud(x + 12, y + 8),
    "window": lambda x, y, s: (f'<rect x="{x - 17}" y="{y - 13}" width="34" height="26" {_stroke("subtext")}/>'
                               f'<path d="M{x} {y - 13} v26 M{x - 17} {y} h34" {_stroke("subtext", 1.6)}/>'),
    "lock": lambda x, y, s: (_rect(x - 12, y - 3, 24, 18, "subtext", 4)
                             + f'<path d="M{x - 7} {y - 3} v-5 a7 7 0 0 1 14 0 v5" {_stroke("subtext", 2.6)}/>'),
}


def render_paths_diagram(fields):
    """paths | Title | heads: Who arrives;What the site sees | robot>window;Route;detail;Seen;detail | *... | note: ..."""
    title, (rows, named) = fields[0], _split_named(fields[1:], ("heads", "note"))
    heads = [h for h in _cells(named.get("heads", "")) if h]
    if len(heads) != 2:
        raise ExplainerSpecError("a paths figure needs 'heads:' with two column names")
    rows = [_marked(r) for r in rows]
    if not 2 <= len(rows) <= 5:
        raise ExplainerSpecError(f"a paths figure needs 2 to 5 routes, got {len(rows)}")
    _one_mark(rows, "paths")
    right, cell_w = 392, 122
    out, y0 = _head(title)
    out += [_text(88, y0 + 10, _fits(heads[0], 225, 12.5, "bold", "the first heading"), 12.5, 700, "subtext"),
            _text(right, y0 + 10, _fits(heads[1], 126, 12.5, "bold", "the second heading"), 12.5, 700, "subtext", "middle")]
    top, h = y0 + 22, 106
    out.append(_rect(328, top, 128, h * len(rows), "card", 6))
    for i, (row, hot) in enumerate(rows):
        cells = _cells(row)
        if len(cells) != 5 or ">" not in cells[0]:
            raise ExplainerSpecError(
                f"paths route {i + 1} needs 'icon>icon;Route;detail;Seen as;detail', got {len(cells)} cells")
        icons = [c.strip().lower() for c in cells[0].split(">", 1)]
        for name in icons:
            if name not in ICONS:
                raise ExplainerSpecError(f"paths route {i + 1}: unknown icon '{name}' (use {', '.join(ICONS)})")
        y = top + i * h
        if hot:
            out += _mark(y, h)
        elif i and not rows[i - 1][1]:
            out.append(f'<line x1="{X0}" y1="{y}" x2="{X1}" y2="{y}" stroke="var(--border)" stroke-width="1"/>')
        name = _fits(cells[1], 232, 15, "bold", f"route {i + 1}'s name")
        detail = _fits(cells[2], 232, 13.5, "regular", f"route {i + 1}'s detail") if cells[2] else ""
        out += [ICONS[icons[0]](54, y + 53, 1.0), _text(88, y + 32, name, 15, 700), _text(88, y + 51, detail, 13.5, 400, "subtext"),
                f'<line x1="90" y1="{y + 76}" x2="308" y2="{y + 76}" stroke="var(--subtext)" stroke-width="2" '
                'stroke-dasharray="1 7" stroke-linecap="round"/>',
                f'<path d="M309 {y + 71} l6 5 l-6 5" {_stroke("subtext")}/>',
                ICONS[icons[1]](right, y + 33, .7 if icons[1].startswith("robot") else 1.0)]
        seen = _fits(cells[3], cell_w, 13, "bold", f"route {i + 1}'s result")
        more = _fits(cells[4], cell_w, 13, "regular", f"route {i + 1}'s result detail") if cells[4] else ""
        out += [_text(right, y + 75, seen, 13, 700, "text", "middle"), _text(right, y + 92, more, 13, 400, "subtext", "middle")]
    return _page(out, top + h * len(rows), named.get("note", ""))


# --- alt text ------------------------------------------------------------------------

def explainer_alt_text(kind, fields, takeaway=""):
    """A sentence per row, so a reader who cannot see the figure gets the same facts."""
    title, rest = fields[0].rstrip("."), fields[1:]
    out = [f"{title}."]
    if takeaway:
        out.append(takeaway.rstrip(".") + ".")
    rows, named = _split_named(rest, ("fix", "better", "note", "cols", "context", "heads"))
    cols = _cells(named.get("cols", ""))
    for i, raw in enumerate(rows):
        c = _cells(_marked(raw)[0])
        if kind == "steps":
            out.append(f"Step {i + 1}: " + ". ".join(p.rstrip(".") for p in c[:2] if p) + ".")
        elif kind == "scorecard":
            res = ", ".join(f"{col}: {cell.partition(':')[2].strip()}" for col, cell in zip(cols, c[2:], strict=False))
            out.append(f"{c[0]}: {res}.")
        else:
            out.append(f"{c[1]}: {' '.join(p for p in c[3:5] if p).rstrip('.')}.")
    for key in ("fix", "better"):
        if named.get(key):
            out.append(f"{key.capitalize()}: {named[key].rstrip('.')}.")
    return " ".join(out).replace("[", "(").replace("]", ")")
