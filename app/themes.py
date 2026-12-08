"""Colour roles and ready-made setups for the Customize screen (the same idea as ScrapeArc's).

Colours are grouped by the box they belong to (a background and what is drawn on it). Every setup is checked against
the WCAG AA contrast minimums (tests/test_themes.py): 4.5:1 for text on its box, 3:1 for borders, bars and marks.
The keys are the page's CSS variable names (--bg, --surface ...).
"""

GROUPS = [
    ("Page", [("bg", "Background"), ("fg", "Text"), ("muted", "Faint text (hints, times)"), ("line", "Borders & dividers")]),
    ("Panels & pop-ups", [("surface", "Background"), ("surface-2", "Inner boxes (search, switches, list headers)")]),
    ("Input boxes", [("line-strong", "Border")]),
    ("Calendar", [("calacc", "Main buttons, today & accent"), ("calaccfg", "Text on main buttons")]),
    ("Food", [("foodacc", "Main buttons & accent"), ("foodaccfg", "Text on main buttons")]),
    ("Status", [("danger", "Expired, urgent & delete"), ("warn", "Use soon"), ("ok", "Fresh")]),
]
ROLES = [k for _, fields in GROUPS for k, _ in fields]

# colour -> (the box it sits on, minimum ratio). Shown as a badge on the Customize screen.
PAIRS = {"fg": ("bg", 4.5), "muted": ("bg", 4.5), "calaccfg": ("calacc", 4.5), "foodaccfg": ("foodacc", 4.5),
         "line-strong": ("surface", 3), "danger": ("surface", 3), "warn": ("surface", 3), "ok": ("surface", 3)}
# also required of every setup (colours that appear on more than one kind of box)
EXTRA_PAIRS = [("fg", "surface", 4.5), ("muted", "surface", 4.5), ("fg", "surface-2", 4.5),
               ("muted", "surface-2", 4.5), ("#ffffff", "danger", 4.5)]

SETUPS = [
    ("Midnight blue", "Deep navy, blue buttons", "dark", {
        "bg": "#0a1224", "fg": "#e8edf7", "muted": "#9aa6bf", "line": "#22304f", "surface": "#111c33",
        "surface-2": "#18264a", "line-strong": "#6176a3", "calacc": "#2563eb", "calaccfg": "#ffffff",
        "foodacc": "#15803d", "foodaccfg": "#ffffff", "danger": "#c92a2a", "warn": "#f59e0b", "ok": "#34d399"}),
    ("Graphite", "Neutral dark grey, calm teal", "dark", {
        "bg": "#151618", "fg": "#ececee", "muted": "#a3a6ad", "line": "#2c2f33", "surface": "#1d1f22",
        "surface-2": "#26292d", "line-strong": "#6b7078", "calacc": "#0f766e", "calaccfg": "#ffffff",
        "foodacc": "#15803d", "foodaccfg": "#ffffff", "danger": "#c92a2a", "warn": "#f59e0b", "ok": "#4ade80"}),
    ("Forest", "Dark green, soft and natural", "dark", {
        "bg": "#0f1d17", "fg": "#e4f1e8", "muted": "#9fb8a8", "line": "#21392b", "surface": "#16291f",
        "surface-2": "#1d3528", "line-strong": "#5f8a70", "calacc": "#b45309", "calaccfg": "#ffffff",
        "foodacc": "#2f7d4a", "foodaccfg": "#ffffff", "danger": "#dc2626", "warn": "#fbbf24", "ok": "#86efac"}),
    ("High contrast dark", "Black and white, yellow highlights", "dark", {
        "bg": "#000000", "fg": "#ffffff", "muted": "#d0d0d0", "line": "#5c5c5c", "surface": "#0d0d0d",
        "surface-2": "#1a1a1a", "line-strong": "#bdbdbd", "calacc": "#ffd400", "calaccfg": "#000000",
        "foodacc": "#7fff7f", "foodaccfg": "#000000", "danger": "#dc2626", "warn": "#ffb347", "ok": "#7fffd4"}),
    ("Daylight", "Clean white, blue accents", "light", {
        "bg": "#f4f6fa", "fg": "#18202e", "muted": "#566074", "line": "#dde2ec", "surface": "#ffffff",
        "surface-2": "#eef2f8", "line-strong": "#7c879c", "calacc": "#1d4ed8", "calaccfg": "#ffffff",
        "foodacc": "#15803d", "foodaccfg": "#ffffff", "danger": "#c92a2a", "warn": "#b45309", "ok": "#15803d"}),
    ("Paper", "Warm cream, like a notebook", "light", {
        "bg": "#f4ecd8", "fg": "#33291c", "muted": "#665742", "line": "#e2d6b8", "surface": "#fbf6e8",
        "surface-2": "#f1e8d0", "line-strong": "#8c7a5a", "calacc": "#7a4f00", "calaccfg": "#ffffff",
        "foodacc": "#3f6212", "foodaccfg": "#ffffff", "danger": "#b42318", "warn": "#a16207", "ok": "#3f6212"}),
    ("Rose", "Light pink, gentle", "light", {
        "bg": "#fff1f4", "fg": "#3b1d28", "muted": "#6f4a57", "line": "#f3d5de", "surface": "#ffffff",
        "surface-2": "#ffe9ef", "line-strong": "#a77486", "calacc": "#be185d", "calaccfg": "#ffffff",
        "foodacc": "#15803d", "foodaccfg": "#ffffff", "danger": "#b42318", "warn": "#b45309", "ok": "#15803d"}),
    ("High contrast light", "White and black, strong blue", "light", {
        "bg": "#ffffff", "fg": "#000000", "muted": "#3d3d3d", "line": "#9a9a9a", "surface": "#ffffff",
        "surface-2": "#f0f0f0", "line-strong": "#595959", "calacc": "#0b3d91", "calaccfg": "#ffffff",
        "foodacc": "#14532d", "foodaccfg": "#ffffff", "danger": "#a50e0e", "warn": "#8a4b00", "ok": "#14532d"}),
]

# how strongly each setup fades a background picture into its page colour (0 = not at all)
FADE = {"Midnight blue": "0.55", "Graphite": "0.6", "Forest": "0.55", "High contrast dark": "0.8", "Daylight": "0.7",
        "Paper": "0.7", "Rose": "0.7", "High contrast light": "0.85"}


def _lum(h: str) -> float:
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def contrast(a: str, b: str) -> float:
    x, y = _lum(a), _lum(b)
    return (max(x, y) + 0.05) / (min(x, y) + 0.05)


def problems(colors: dict) -> list[str]:
    """Every pair in a setup that is below its minimum, as readable strings ([] = all fine)."""
    pick = lambda k: k if k.startswith("#") else colors[k]
    checks = [(k, o, need) for k, (o, need) in PAIRS.items()] + EXTRA_PAIRS
    return [f"{k} on {o}: {contrast(pick(k), pick(o)):.2f} < {need}" for k, o, need in checks
            if contrast(pick(k), pick(o)) < need]


def config() -> dict:
    """What the Customize screen needs."""
    return {"groups": [[t, [[k, label] for k, label in f]] for t, f in GROUPS], "roles": ROLES,
            "pairs": {k: list(v) for k, v in PAIRS.items()},
            "setups": [{"name": n, "desc": d, "scheme": s, "colors": c, "dim": FADE[n]} for n, d, s, c in SETUPS]}
