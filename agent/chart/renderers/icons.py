"""Icons for the scene figures. Each is drawn around (0, 0) in a box about 64 units square.

They hold no text (scripts/check-svg.mjs measures text without following transforms) and
take colour only from the theme tokens, so dark mode works. The set comes from the figures
drawn by hand for the figure sweep of 2026-12-20.
"""


def _s(colour, width=2.4):
    return (f'fill="none" stroke="var(--{colour})" stroke-width="{width}" '
            'stroke-linecap="round" stroke-linejoin="round"')


def _r(x, y, w, h, fill, rx=0, line=None):
    edge = f' stroke="var(--{line})" stroke-width="1.6"' if line else ""
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="var(--{fill})" rx="{rx}"{edge}/>'


def _c(x, y, r, fill):
    return f'<circle cx="{x}" cy="{y}" r="{r}" fill="var(--{fill})"/>'


def _p(d, colour, width=2.4):
    return f'<path d="{d}" {_s(colour, width)}/>'


def _f(d, fill):
    return f'<path d="{d}" fill="var(--{fill})"/>'


def _g(x, y, s, body):
    return f'<g transform="translate({x} {y}) scale({s})">{body}</g>'


def _bot(mouth="flat", fill="subtext", arms="M-20 12 L-27 25 M20 12 L27 25", eyes=True):
    out = [_p("M0 -30 V-22", fill, 2), _c(0, -32, 3.2, "c0"), _r(-18, -23, 36, 25, fill, 8), _r(-20, 6, 40, 26, fill, 8),
           _p(arms, fill, 5)]
    out.append(_c(-7, -11, 3.6, "bg") + _c(7, -11, 3.6, "bg") if eyes
               else _p("M-10.5 -10 q3.5 3.5 7 0 M3.5 -10 q3.5 3.5 7 0", "bg", 2.2))
    out.append({"flat": _p("M-4 -4 h8", "bg", 1.8), "smile": _p("M-5 -5.5 q5 4.5 10 0", "bg", 1.8),
                "oh": '<ellipse cx="0" cy="-3.4" rx="2.6" ry="3" fill="var(--bg)"/>'}[mouth])
    return "".join(out)


def _body(fill="text"):
    return _c(0, -14, 12, fill) + _f("M-23 25 a23 23 0 0 1 46 0 z", fill)


def _sheet(x=0, y=0):
    return _r(x - 17, y - 23, 34, 46, "bg", 3, "subtext")


_TICKS = "M-11 -12 l3 3 l5 -6 M-11 2 l3 3 l5 -6 M-11 16 l3 3 l5 -6"
_FLAME = "M0 -24 C4 -12 16 -8 16 6 A16 16 0 0 1 -16 6 C-16 -2 -10 -6 -8 -14 C-4 -10 -2 -12 0 -24 Z"

_SHAPES = {
    # who
    "robot": _bot(),
    "robot-happy": _bot("smile"),
    "robot-worried": _bot("oh"),
    "robot-asleep": _bot(eyes=False),
    "robot-team": (_g(-18, 6, .62, _bot()) + _g(18, 6, .62, _bot()) + _g(0, -4, .7, _bot(fill="c0"))),
    "person": _body(),
    "people": _g(-17, 4, .72, _body("subtext")) + _g(17, 4, .72, _body("subtext")) + _g(0, 2, .9, _body()),
    "referee": (_g(-6, 5, .95, _body()) + _p("M10 14 L22 -10", "text", 6)
                + '<g transform="translate(24 -20) rotate(12)">' + _r(-9, -12, 18, 25, "c0", 2) + "</g>"),
    "lifeguard": (_g(4, -13, .62, _body()) + _r(-17, 3, 42, 6, "text", 2) + _p("M-11 9 L-17 31 M19 9 L25 31 M-14 21 H22", "text", 3.4)
                  + f'<circle cx="-24" cy="-10" r="8" {_s("c0", 5)}/>'),
    # access
    "key": f'<circle cx="-14" cy="0" r="11" {_s("subtext", 6.5)}/>' + _p("M-3 0 H27 M17 0 V11 M26 0 V11", "subtext", 6.5),
    "card": _r(-30, -20, 60, 40, "c0", 6) + _r(-30, -11, 60, 8, "on-accent") + _p("M-20 9 H4", "on-accent", 2.6),
    "badge": (_p("M0 -31 V-22", "subtext", 3) + _r(-18, -22, 36, 48, "bg", 4, "subtext") + _g(0, 0, .62, _body("c0"))
              + _p("M-9 21 H9", "subtext", 2)),
    "passport": _r(-19, -27, 38, 54, "c0", 5) + _c(0, -5, 13, "on-accent") + _g(0, -5, .42, _body("c0")) + _p("M-10 17 H10", "on-accent", 2.4),
    "lock": _p("M-12 -4 V-12 a12 12 0 0 1 24 0 V-4", "c0", 5) + _r(-20, -5, 40, 32, "c0", 5) + _c(0, 10, 4, "on-accent"),
    "door-open": _r(-17, -27, 34, 54, "bg", 0, "subtext") + _f("M-17 -27 L5 -20 V33 L-17 27 Z", "c0") + _c(1, 6, 2.2, "on-accent"),
    "door-closed": _r(-17, -27, 34, 54, "subtext", 2) + _c(10, 2, 2.8, "bg"),
    "fence": ("".join(_f(f"M{x} 26 V-16 l5.5 -8 l5.5 8 V26 Z", "subtext") for x in (-30, -13, 4, 21)) + _p("M-32 -5 H34 M-32 14 H34", "subtext", 4)),
    "shield": _f("M0 -29 L25 -20 V-1 C25 14 14 25 0 31 C-14 25 -25 14 -25 -1 V-20 Z", "c0") + _p("M-10 0 l7 8 l13 -16", "on-accent", 4),
    # work and evidence
    "document": _sheet() + _p("M-10 -13 H10 M-10 -4 H10 M-10 5 H10 M-10 14 H3", "subtext", 2),
    "checklist": _sheet() + _p(_TICKS, "c0", 2.2) + _p("M2 -11 H11 M2 3 H11 M2 17 H11", "subtext", 2),
    "paper-stack": "".join(_r(-26 + (i * 7) % 5, 18 - i * 9, 48, 7.5, "bg", 2, "subtext") for i in range(6)),
    "camera": (_p("M-30 -22 V6 M-30 -8 H-21", "subtext", 4.5) + '<g transform="rotate(14)">' + _r(-22, -14, 40, 23, "subtext", 4)
               + _r(18, -9, 9, 14, "subtext", 2) + _c(-13, -2, 3.2, "bg") + "</g>" + _p("M29 8 L36 16 M22 13 L25 23", "c0", 2)),
    "magnifier": '<circle cx="5" cy="-6" r="17" fill="var(--bg)" stroke="var(--c0)" stroke-width="5"/>' + _p("M-8 8 L-24 25", "c0", 7),
    "dashboard": _r(-29, -23, 58, 39, "bg", 4, "subtext") + _p("M-17 8 V0 M-6 8 V-8 M5 8 V-3 M16 8 V-13", "c0", 4.5) + _p("M-12 24 H12", "subtext", 4),
    "chart-rising": _r(-27, -25, 54, 52, "bg", 4, "subtext") + "".join(_r(-19 + i * 10.5, 19 - (8 + i * 9), 7, 8 + i * 9, "c0", 1) for i in range(4)),
    "calendar": _r(-26, -23, 52, 49, "bg", 4, "subtext") + _r(-26, -23, 52, 12, "subtext", 4) + _p("M-14 1 H-10 M-2 1 H2 M10 1 H14 M-14 13 H-10 M-2 13 H2", "c0", 5),
    "clock": '<circle cx="0" cy="0" r="25" fill="var(--bg)" stroke="var(--subtext)" stroke-width="3.4"/>' + _p("M0 -14 V0 L11 7", "c0", 3.6),
    "bug": (_p("M-10 -6 L-20 -13 M-12 3 H-22 M-10 12 L-20 19 M10 -6 L20 -13 M12 3 H22 M10 12 L20 19 M-5 -17 L-10 -25 M5 -17 L10 -25", "text", 3)
            + _c(0, -13, 7, "text") + '<ellipse cx="0" cy="5" rx="12" ry="15" fill="var(--text)"/>' + _p("M0 -7 V18", "bg", 2)),
    # everyday comparisons
    "bell": _f("M-18 13 C-13 7 -14 -2 -13 -8 A13 13 0 0 1 13 -8 C14 -2 13 7 18 13 Z", "c0") + _c(0, 21, 5, "c0") + _p("M-26 -13 q-5 9 0 18 M26 -13 q5 9 0 18", "subtext", 2.6),
    "toast": (_f("M-23 -4 q-8 -14 8 -16 H15 q16 2 8 16 V22 q0 4 -4 4 H-19 q-4 0 -4 -4 Z", "subtext") + _p("M-12 0 H12 M-12 10 H5", "bg", 2.6)
              + _p("M-8 -24 q-4 -4 0 -8 M8 -24 q-4 -4 0 -8", "subtext", 2.4)),
    "house": _f("M-31 0 L0 -27 L31 0 V28 H-31 Z", "subtext") + _r(-8, 6, 16, 22, "bg"),
    "house-fire": (_f("M-31 0 L0 -27 L31 0 V28 H-31 Z", "subtext") + _g(0, 9, 1.05, _f(_FLAME, "c0"))
                   + _g(0, 9, 1.05, _f("M0 0 C3 5 7 6 7 12 A7 7 0 0 1 -7 12 C-7 6 -2 6 0 0 Z", "bg"))),
    "car": (_p("M-28 24 H28", "subtext", 2.6) + _f("M-29 13 V0 H-22 L-14 -14 H9 L18 0 L29 4 V13 q0 3 -3 3 H-26 q-3 0 -3 -3 Z", "c0")
            + _f("M-15 0 L-10 -9 H-2 V0 Z M2 0 V-9 H7 L12 0 Z", "on-accent")
            + "".join(_c(x, 16, 7, "text") + _c(x, 16, 2.6, "bg") for x in (-16, 16))),
    "bank": (_f("M-29 -9 L0 -27 L29 -9 V-5 H-29 Z", "subtext") + "".join(_r(x, -2, 7, 20, "subtext") for x in (-23, -10, 3, 16)) + _r(-29, 21, 58, 6, "subtext")),
    "envelope": _r(-28, -19, 56, 39, "bg", 4, "subtext") + _p("M-25 -14 L0 5 L25 -14", "c0", 3),
    "stop-sign": _f("M-12 -28 H12 L28 -12 V12 L12 28 H-12 L-28 12 V-12 Z", "c0") + _r(-16, -4.5, 32, 9, "on-accent", 2),
    "thermometer": (_r(-8, -29, 16, 42, "bg", 8, "subtext") + _c(0, 19, 13, "c0") + _p("M0 14 V-10", "c0", 6)
                    + _p("M14 -20 H20 M14 -9 H20 M14 2 H20", "subtext", 2.4)),
    "traffic-light": _r(-15, -30, 30, 60, "subtext", 8) + _c(0, -17, 7, "bg") + _c(0, 0, 7, "bg") + _c(0, 17, 7, "c0"),
    "plane": _f("M0 -30 C5 -30 6 -20 6 -12 L30 4 V11 L6 4 L5 18 L13 25 V30 L0 26 L-13 30 V25 L-5 18 L-6 4 L-30 11 V4 L-6 -12 C-6 -20 -5 -30 0 -30 Z", "c0"),
    "scales": (_p("M0 -26 V24 M-14 26 H14 M-24 -17 H24", "subtext", 4) + _p("M-24 -17 L-32 4 H-16 Z M24 -17 L16 4 H32 Z", "subtext", 2)
               + _f("M-34 4 H-14 a10 9 0 0 1 -20 0 Z M14 4 H34 a10 9 0 0 1 -20 0 Z", "c0")),
    "receipt": (_f("M-17 -28 H17 V27 L11 22 L5.5 27 L0 22 L-5.5 27 L-11 22 L-17 27 Z", "subtext") + _p("M-9 -17 H9 M-9 -8 H9 M-9 1 H3", "bg", 2.4)
                + _p("M-9 11 H9", "bg", 4)),
    "first-aid": _p("M-9 -17 V-24 H9 V-17", "subtext", 4) + _r(-28, -17, 56, 42, "subtext", 6) + _p("M0 -7 V15 M-11 4 H11", "bg", 7),
    "window": _r(-29, -22, 58, 44, "bg", 4, "subtext") + _r(-29, -22, 58, 11, "subtext", 4) + _p("M-19 2 H19 M-19 12 H6", "c0", 2.6),
}

SCENE_ICONS = tuple(_SHAPES)


def draw_icon(name, x, y, s=1.0):
    return _g(x, y, s, _SHAPES[name])
