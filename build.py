#!/usr/bin/env python3
"""Draws the panels in README.md from live GitHub and Gerrit data.

    GITHUB_TOKEN=$(gh auth token) python3 build.py            # fetch, then draw
    python3 build.py --offline                                # redraw from data.json
    python3 build.py --offline --preview                      # also write preview.html

Text is drawn as outlines, so it looks the same on every computer.
"""
import datetime as dt
import html
import itertools
import json
import math
import os
import re
import sys
import urllib.request
from pathlib import Path

from fontTools.misc.transform import Transform
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

# ---------------------------------------------------------------- what to show

LOGIN = "ebootehsaz"
NAME = "Ethan Bootehsaz"
HERO_ALT = f"{NAME}. A drone flies over a relief map of my GitHub activity."
WEEKS = 27  # in the hero
SINCE = 2022  # the first year in the activity panel
KINDS = ["Commits", "Issues", "Pull requests", "Code review"]
# One row for each open source project. A row disappears if "api" says the change was rejected.
OPEN_SOURCE = [
    {
        "slug": "trusted-firmware-a", "icon": "firmware", "name": "Trusted Firmware-A",
        "text": "Fixed Arm's boot firmware build on macOS, where toolchain detection failed with a misleading error.",
        "url": "https://review.trustedfirmware.org/c/TF-A/trusted-firmware-a/+/56130",
        "api": "https://review.trustedfirmware.org/changes/56130",
    },
    {
        "slug": "llvm", "icon": "tools", "name": "LLVM",
        "text": "Makes clang-format respect a subfolder's C settings instead of silently ignoring them.",
        "url": "https://github.com/llvm/llvm-project/pull/255936",
        "api": "https://api.github.com/repos/llvm/llvm-project/pulls/255936",
    },
    {
        "slug": "px4-autopilot", "icon": "flight", "name": "PX4 Autopilot",
        "text": "Gets the drone autopilot's tests building on macOS again.",
        "url": "https://github.com/PX4/PX4-Autopilot/pull/30553",
        "api": "https://api.github.com/repos/PX4/PX4-Autopilot/pulls/30553",
    },
]
MINE = f"https://github.com/{LOGIN}"
FEATURED = [
    {
        "slug": "search-and-rescue", "icon": "person", "side": "Swift, Core ML",
        "name": "Search and rescue vision for drones",
        "text": "Built for drones to spot people on the ground with no signal, using a fine-tuned YOLOv8 model. Prototyped and demoed on an iPhone.",
        "url": f"{MINE}/Human-Detection-in-Drone-Imagery-for-Search-and-Rescue-Operations-main",
    },
    {
        "slug": "web-attack-lab", "icon": "shield", "side": "Python, Flask",
        "name": "Web attack lab",
        "text": "A deliberately vulnerable app that teaches stored XSS and CSRF, including how an attack gets past SameSite cookies.",
        "url": f"{MINE}/webvuln",
    },
    {
        "slug": "laser-tripwire", "icon": "beam", "side": "ROS, Python, C++",
        "name": "Laser tripwire for robots",
        "text": "Turns a broken laser beam into a live object count that any part of a robot can subscribe to.",
        "url": f"{MINE}/LasorSensorCounting",
    },
    {
        "slug": "clinical-screening", "icon": "classify", "side": "TensorFlow, scikit-learn",
        "name": "PCOS screening from clinical data",
        "text": "Tested a neural network against logistic regression on 541 patient records. The simpler model won, at 86% accuracy.",
        "url": f"{MINE}/Analysis-and-Detection-of-PCOS",
    },
    {
        "slug": "news-bias", "icon": "article", "side": "React, Flask, MongoDB",
        "name": "AI news bias analysis",
        "text": "Checks articles for political bias using an LLM and vector search.",
        "url": "https://github.com/SWEES-news",
    },
    {
        "slug": "robot-firmware", "icon": "chip", "side": "C++, STM32, PID",
        "name": "Competition robot firmware",
        "text": "Motor control for the sentry robot's dual feeder and four-flywheel launcher, plus the serial link to its vision computer.",
        "url": "https://github.com/NYU-Robomaster-Ultraviolet/Main-Repository-Type-A",
    },
    {
        "slug": "sign-to-speech", "icon": "speech", "side": "Next.js, Python",
        "name": "Sign language to speech prototype",
        "text": "A team prototype for turning signing into spoken audio.",
        "url": "https://github.com/harrisonjpearl/ASL2Speech",
    },
    {
        "slug": "event-alerts", "icon": "bell", "side": "GitHub Actions, webhooks",
        "name": "Serverless event alerts",
        "text": "Checks a live sports API on a schedule, applies the business rules and pushes alerts through webhooks, with no server to run.",
        "url": f"{MINE}/dodgerswin",
    },
    {
        "slug": "meeting-analytics", "icon": "bars", "side": "Python, pandas",
        "name": "Meeting engagement analytics",
        "text": "Turns a raw Zoom export into who watched, for how long, and how they compare.",
        "url": f"{MINE}/zoom-recording-analytics",
    },
    {
        "slug": "private-slideshow", "icon": "photo", "side": "JavaScript",
        "name": "Private photo slideshow",
        "text": "Runs entirely in the browser, so your photos never leave your device.",
        "url": f"{MINE}/slideshow",
    },
    {
        "slug": "financial-news", "icon": "trend", "side": "Python, LLM",
        "name": "Financial news, condensed",
        "text": "Extracts an article and uses an LLM to return a 60-second brief as structured data, with a choice of model tiers.",
        "url": f"{MINE}/web-scraping",
    },
    {
        "slug": "realtime-multiplayer", "icon": "phones", "side": "Swift, Firebase",
        "name": "Real-time multiplayer on iOS",
        "text": "Keeps two phones in sync through a cloud database, with live updates, turn locking, rematches and invite codes.",
        "url": f"{MINE}/TicTacToe",
    },
]

# Land tints run from low to high ground, as on an aeronautical chart. The route
# is magenta because that is the colour of the active route on a flight display.
# Aircraft carry high-visibility orange, and everything they scan with is green.
THEMES = {
    "light": {
        "sky": "#dcebf3", "ink": "#14304a", "soft": "#48647c", "route": "#b0125f",
        "open": "#1f6aa8", "grid": "#8fb39a", "side": "#8aa98f", "contour": "#5b4a2e",
        "land": ["#c3dcb8", "#d3e2ae", "#e9e3a0", "#eccb7f", "#dda562", "#c17f4c", "#9d5f40", "#f4efe8"],
        "body": "#ffffff", "accent": "#e0601a", "scan": "#08682f", "skin": ["#7f97aa", "#ffffff"], "edge": "#14304a", "disc": "#14304a", "blank": "#c6dbe7",
        "heat": ["#93bf86", "#d8bf4f", "#d98f45", "#ae5b36", "#74321f"],
        "core": ["#c3dcb8", "#eccb7f", "#c17f4c", "#9d5f40"], "rowink": "#14304a", "rowsoft": "#48647c",
    },
    "dark": {
        "sky": "#12283d", "ink": "#e6f0f6", "soft": "#9db6c8", "route": "#ff5fa8",
        "open": "#6db6ee", "grid": "#457b75", "side": "#183f42", "contour": "#f3dfb4",
        "land": ["#24524f", "#38654f", "#5f7a4b", "#90894a", "#b98d4c", "#cf8a55", "#d9a583", "#f6ebe0"],
        "body": "#12283d", "accent": "#ff9d4d", "scan": "#5fdc98", "skin": ["#56738b", "#f3f8fb"], "edge": "#0a1826", "disc": "#b9c0c6", "blank": "#1d3a53",
        "heat": ["#3d7d63", "#94984a", "#d79a4a", "#f08f5e", "#ffe3c8"],
        "core": ["#3d7d63", "#c9a24a", "#d9825a", "#e8b89a"], "rowink": "#e6f0f6", "rowsoft": "#9db6c8",
    },
}

ROOT = Path(__file__).resolve().parent
PANELS = ROOT / "panels"
DATA = ROOT / "data.json"

# ----------------------------------------------------------------------- data


def fetch_json(url, body=None):
    headers = {"User-Agent": "profile-panel"}
    if url.startswith("https://api.github.com/"):  # the token must never go anywhere else
        headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    request = urllib.request.Request(url, json.dumps(body).encode() if body else None, headers)
    with urllib.request.urlopen(request, timeout=30) as reply:
        return json.loads(reply.read().decode().removeprefix(")]}'"))  # Gerrit adds this prefix


def fetch_days():
    """Every day since SINCE. GitHub gives at most a year at a time, and the last one ends today."""
    part = "contributionCalendar { weeks { contributionDays { date contributionCount } } }"
    past = "".join(
        f'y{year}: contributionsCollection(from: "{year}-01-01T00:00:00Z", to: "{year}-12-31T23:59:59Z") {{ {part} }} '
        for year in range(SINCE, dt.date.today().year)
    )
    query = f"query($login: String!) {{ user(login: $login) {{ {past} latest: contributionsCollection {{ {part} }} }} }}"
    found = fetch_json("https://api.github.com/graphql", {"query": query, "variables": {"login": LOGIN}})
    if found.get("errors"):
        raise RuntimeError(found["errors"])
    years = [year["contributionCalendar"]["weeks"] for year in found["data"]["user"].values()]
    days = {d["date"]: d["contributionCount"] for weeks in years for w in weeks for d in w["contributionDays"]}
    return {date: n for date, n in days.items() if date >= f"{SINCE}-01-01"}


def fetch_mix():
    """Each year's "Activity overview", as every visitor to the profile can see it. The API doesn't have it."""
    years = {}
    for year in range(SINCE, dt.date.today().year + 1):
        url = f"{MINE}?action=show&controller=profiles&tab=contributions&user_id={LOGIN}&from={year}-01-01&to={year}-12-31"
        request = urllib.request.Request(url, headers={"User-Agent": "profile-panel", "X-Requested-With": "XMLHttpRequest"})
        with urllib.request.urlopen(request, timeout=30) as reply:
            found = re.search(r'data-percentages="([^"]+)"', reply.read().decode())
        if found:  # a year without contributions has none
            years[str(year)] = json.loads(html.unescape(found[1]))
    if not years:
        raise RuntimeError("the profile page has no activity overview")
    return years


def fetch_rejected(change):
    """Was the change closed without being merged? GitHub and Gerrit each say it their own way."""
    found = fetch_json(change["api"])
    return found["status"] == "ABANDONED" if "status" in found else found["state"] == "closed" and not found["merged"]


def load(offline):
    """Fetch everything. Whatever can't be fetched keeps its last good value."""
    wanted = {"days": fetch_days, "mix": fetch_mix} | {c["slug"]: lambda c=c: fetch_rejected(c) for c in OPEN_SOURCE}
    old = json.loads(DATA.read_text()) if DATA.exists() else {}
    data = {key: old[key] for key in wanted if key in old}
    if not offline:
        for key, fetch in wanted.items():
            try:
                data[key] = fetch()
            except Exception as error:
                print(f"::warning::Could not fetch {key}, keeping the old data: {error}")
    if missing := wanted.keys() - data.keys():
        sys.exit(f"Never fetched, so there is nothing to draw: {', '.join(sorted(missing))}")
    DATA.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")
    return data


def last_weeks(days, count):
    """The end of the calendar, in whole weeks that start on Sunday."""
    today = dt.date.fromisoformat(max(days))
    start = today - dt.timedelta(days=today.isoweekday() % 7 + 7 * (count - 1))
    return {date: n for date, n in days.items() if date >= start.isoformat()}


# ----------------------------------------------------------------------- text


class Face:
    def __init__(self, path):
        font = TTFont(path)
        self.cmap, self.glyphs = font.getBestCmap(), font.getGlyphSet()
        self.em = font["head"].unitsPerEm

    def width(self, text, size):
        return sum(self.glyphs[self.name(c)].width for c in text) * size / self.em

    def name(self, char):
        return self.cmap.get(ord(char), ".notdef")

    def path(self, text, x, y, size, css, anchor="start"):
        if anchor == "end":
            x -= self.width(text, size)
        elif anchor == "middle":
            x -= self.width(text, size) / 2
        scale = size / self.em
        pen = SVGPathPen(self.glyphs, ntos=lambda v: f"{v:.1f}".rstrip("0").rstrip("."))
        for char in text:
            glyph = self.glyphs[self.name(char)]
            glyph.draw(TransformPen(pen, Transform(scale, 0, 0, -scale, x, y)))
            x += glyph.width * scale
        return f'<path class="{css}" d="{pen.getCommands()}"/>'

    def wrap(self, text, size, width):
        """Break into as few lines as possible, then even out their lengths."""
        lines = self.fill(text, size, width)
        while len(lines) > 1 and len(tighter := self.fill(text, size, width - 8)) == len(lines):
            lines, width = tighter, width - 8
        return lines

    def fill(self, text, size, width):
        lines = [""]
        for word in text.split():
            trial = f"{lines[-1]} {word}".strip()
            if lines[-1] and self.width(trial, size) > width:
                lines.append(word)
            else:
                lines[-1] = trial
        return lines


REGULAR = Face(ROOT / "fonts/B612-Regular.ttf")
BOLD = Face(ROOT / "fonts/B612-Bold.ttf")

# -------------------------------------------------------------------- terrain


def mix(a, b, t):
    pair = zip(*[[int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in (a, b)])
    return "#" + "".join(f"{round(p + (q - p) * t):02x}" for p, q in pair)


def clip(points, level, keep_above):
    """Cut a polygon of (x, y, height) points at one height."""
    out = []
    for i, b in enumerate(points):
        a = points[i - 1]
        a_in, b_in = ((p[2] >= level) == keep_above for p in (a, b))
        if a_in != b_in:
            t = (level - a[2]) / (b[2] - a[2])
            out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, level))
        if b_in:
            out.append(b)
    return out


def tenths(points, close="z"):
    """A path in whole tenths of a pixel, with relative steps, to keep the files small."""
    pts = [(round(p[0] * 10), round(p[1] * 10)) for p in points]
    steps = [(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:])]
    return f"M{pts[0][0]} {pts[0][1]}l" + " ".join(f"{x} {y}" for x, y in steps).replace(" -", "-") + close


class Terrain:
    """One column per week, one row per weekday, Sunday at the back as on GitHub."""

    STEP_U, STEP_V, BANDS, SHADES = 4, 3, 8, 15
    PAD_U, PAD_V = 2, 5 / 3  # empty ground around the data, in weeks and in days

    def __init__(self, days, box):
        self.box = box
        dates = sorted(days)
        self.first, self.today = (dt.date.fromisoformat(d) for d in (dates[0], dates[-1]))
        self.weeks = (self.today - self.first).days // 7 + 1
        top = max(max(days.values()), 1)
        self.cells = {}
        for date, count in days.items():
            n = (dt.date.fromisoformat(date) - self.first).days
            if count:
                self.cells[n // 7, 6 - n % 7] = math.sqrt(count / top)

    def height(self, u, v):
        total = 0
        for (cu, cv), h in self.cells.items():
            d = (u - cu) ** 2 / 0.42 + (v - cv) ** 2 / 0.62
            if d < 9:
                total += h * math.exp(-d)
        # Keep the crowded weeks from piling up past the tallest single day.
        total = total if total < 0.7 else 0.7 + 0.42 * math.tanh((total - 0.7) / 0.42)
        return max(0, total - 0.012)

    def project(self, u, v, z=0):
        b = self.box
        return b["x"] + u * b["du"] + v * b["shear"], b["y"] - v * b["dv"] - z * b["h"]

    def mesh(self):
        us = [i / self.STEP_U for i in range(-self.PAD_U * self.STEP_U, (self.weeks + self.PAD_U - 1) * self.STEP_U + 1)]
        pad = round(self.PAD_V * self.STEP_V)
        vs = [j / self.STEP_V for j in range(-pad, 6 * self.STEP_V + pad + 1)]
        grid = [[self.height(u, v) for u in us] for v in vs]
        runs, contours, last = [], [], None
        for j in range(len(vs) - 2, -1, -1):
            for i in range(len(us) - 1):
                zs = grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]
                if not any(zs):
                    continue
                corners = (us[i], vs[j]), (us[i + 1], vs[j]), (us[i + 1], vs[j + 1]), (us[i], vs[j + 1])
                quad = [(*self.project(u, v, z), z) for (u, v), z in zip(corners, zs)]
                slope_u = (zs[1] + zs[2] - zs[0] - zs[3]) / 2 * self.STEP_U
                slope_v = (zs[3] + zs[2] - zs[0] - zs[1]) / 2 * self.STEP_V
                nx, ny, nz = -slope_u * 1.5, -slope_v * 1.5, 1.0
                light = (-0.62 * nx - 0.18 * ny + 0.76 * nz) / math.sqrt(nx * nx + ny * ny + nz * nz)
                shade = min(self.SHADES - 1, max(0, round((light + 0.35) / 1.35 * (self.SHADES - 1))))
                for band in range(self.BANDS):
                    piece = clip(quad, band / self.BANDS, True) if band else quad
                    if band < self.BANDS - 1:
                        piece = clip(piece, (band + 1) / self.BANDS, False) if piece else piece
                    if len(piece) < 3:
                        continue
                    d = tenths(piece)
                    css = f"t{band}{shade:x}"
                    if css == last:
                        runs[-1][1] += d
                    else:
                        runs.append([css, d])
                    last = css
                    edge = [p for p in piece if band and abs(p[2] - band / self.BANDS) < 1e-9]
                    if len(edge) == 2:
                        runs.append(["ct", tenths(edge, "")])
                        last = "ct"
                if max(zs) < 1 / self.BANDS:
                    sides = [(quad[0], quad[3])] * (us[i] % 1 == 0) + [(quad[0], quad[1])] * (j % self.STEP_V == pad % self.STEP_V)
                    for side in sides:
                        runs.append(["gd", tenths(side, "")])
                        last = "gd"
        return '<g id="m" transform="scale(.1)">' + "".join(f'<path class="{css}" d="{d}"/>' for css, d in runs) + "</g>"

    def slab(self):
        left, right, front, back = -self.PAD_U, self.weeks + self.PAD_U - 1, -self.PAD_V, 6 + self.PAD_V
        a, b, c, d = (self.project(*p) for p in ((left, front), (right, front), (right, back), (left, back)))
        depth = self.box["slab"]
        poly = lambda pts: "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in pts) + "Z"
        down = lambda p: (p[0], p[1] + depth)
        grid = ""
        for u in range(1 - self.PAD_U, self.weeks + self.PAD_U - 1):
            (x1, y1), (x2, y2) = self.project(u, front), self.project(u, back)
            grid += f"M{x1:.1f} {y1:.1f}L{x2:.1f} {y2:.1f}"
        for v in range(-1, 8):
            (x1, y1), (x2, y2) = self.project(left, v), self.project(right, v)
            grid += f"M{x1:.1f} {y1:.1f}L{x2:.1f} {y2:.1f}"
        return (
            f'<path class="side" d="{poly([a, b, c, down(c), down(b), down(a)])}"/>'
            f'<path class="t0{round(1.11 / 1.35 * (self.SHADES - 1)):x}" d="{poly([a, b, c, d])}"/><path class="grid" d="{grid}"/>'
        )

    def skyline(self):
        """The highest drawn point at each x, for the drone to stay clear of."""
        line = {}
        for i in range(-4, self.weeks * 4 + 1):
            for j in range(-3, 22):
                x, y = self.project(i / 4, j / 3, self.height(i / 4, j / 3))
                line[round(x / 4)] = min(y, line.get(round(x / 4), 1e9))
        return line

    def route(self, clearance, reach):
        line = self.skyline()
        start = self.project(0, 3)[0]
        end = self.project((self.today - self.first).days / 7, 3)[0]
        stops = 72
        xs = [start + (end - start) * i / stops for i in range(stops + 1)]
        ys = [min(y for k, y in line.items() if abs(k * 4 - x) <= reach) - clearance for x in xs]
        for _ in range(3):
            ys = [
                sum(ys[min(max(k, 0), stops)] for k in range(i - 3, i + 4)) / 7 for i in range(stops + 1)
            ]
        return list(zip(xs, ys))

    def fit(self, layout):
        """Lower the hills until the aircraft stays clear of the text and the top edge."""
        room = layout["room"]
        while True:
            route = self.route(layout["clearance"], layout["reach"])
            clear = all(
                y - room > (layout["text"][1] if x - room * 1.7 < layout["text"][0] else room * 0.4) for x, y in route
            )
            if clear or self.box["h"] < 20:
                return route
            self.box = self.box | {"h": self.box["h"] * 0.95}


# ---------------------------------------------------------------------- drone


def drone(size):
    """A quadcopter seen from slightly above, centred on its body."""
    yaw, tilt = math.radians(28), 0.42

    def at(x, y, z=0):
        rx = x * math.cos(yaw) - y * math.sin(yaw)
        ry = x * math.sin(yaw) + y * math.cos(yaw)
        return rx * size, (-ry * tilt - z) * size

    def line(css, *points):
        return f'<path class="{css}" d="M' + "L".join(f"{x:.1f} {y:.1f}" for x, y in points) + '"/>'

    def box(w, d, z0, z1):
        ring = [(-w, -d), (w, -d), (w, d), (-w, d)]
        base, lid = [at(*p, z0) for p in ring], [at(*p, z1) for p in ring]
        shape = lambda pts: "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in pts) + "Z"
        walls = "".join(shape([base[i], base[(i + 1) % 4], lid[(i + 1) % 4], lid[i]]) for i in (2, 3, 0, 1))
        return f'<path class="hull" d="{walls}{shape(lid)}"/>'

    corners = sorted([(1, 1), (-1, 1), (1, -1), (-1, -1)], key=lambda p: at(*p)[1])
    out = []
    for side in (0.34, -0.34):
        out.append(line("leg", at(-0.3, side, -0.05), at(-0.42, side * 1.4, -0.52)))
        out.append(line("leg", at(0.3, side, -0.05), at(0.42, side * 1.4, -0.52)))
        out.append(line("leg", at(-0.62, side * 1.4, -0.52), at(0.62, side * 1.4, -0.52)))

    def arm(px, py):
        hub, (x, y) = at(px * 0.42, py * 0.3), at(px, py)
        top, r = at(px, py, 0.2), 0.62 * size
        spin = ("a" if px * py > 0 else "b") + (" front" if px > 0 else "")
        return (
            line("arm", hub, (x, y)) + line("motor", at(px, py, -0.04), at(px, py, 0.16))
            + f'<g transform="translate({top[0]:.1f} {top[1]:.1f}) scale(1 {tilt})">'
            f'<circle class="disc" r="{r:.1f}"/><path class="blade {spin}" d="M{-r:.1f} 0H{r:.1f}"/></g>'
        )

    out += [arm(*p) for p in corners[:2]]
    out.append(f'<circle class="eye" cx="{at(0.42, -0.1, -0.2)[0]:.1f}" cy="{at(0.42, -0.1, -0.2)[1]:.1f}" r="{size * 0.12:.1f}"/>')
    out.append(box(0.46, 0.3, -0.1, 0.12))
    out.append(box(0.26, 0.16, 0.12, 0.26))
    out += [arm(*p) for p in corners[2:]]
    return "".join(out)


def drone_style(c, scale=1):
    line = lambda width: f"stroke-width:{width * scale:.3g}"
    return (
        f".hull,.eye{{fill:{c['body']};stroke:{c['ink']};{line(1.5)}}}"
        f".leg{{fill:none;stroke:{c['ink']};{line(1.3)}}}.arm{{fill:none;stroke:{c['ink']};{line(3.4)}}}"
        f".motor{{fill:none;stroke:{c['ink']};{line(5.5)}}}"
        f".disc{{fill:{c['ink']};fill-opacity:.1;stroke:{c['ink']};{line(1)}}}"
        f".blade{{stroke:{c['ink']};{line(3.2)}}}.front{{stroke:{c['accent']}}}"
    )


# ------------------------------------------------------------------- aircraft


class Aircraft:
    """A shaded solid, seen from above and in front. Its parts are drawn in the order they are added.

    In metres: x runs to the nose, y to the left wingtip and z up.
    """

    YAW, UP = math.radians(-27), 0.44  # where the nose points on screen, and the sine of the viewer's elevation
    LIGHT = (-0.46, -0.42, 0.78)

    def __init__(self, theme, scale):
        self.c, self.scale, self.out = THEMES[theme], scale, []

    def turn(self, p):
        x, y, z = p
        c, s = math.cos(self.YAW), math.sin(self.YAW)
        return x * c - y * s, x * s + y * c, z

    def at(self, p):
        x, y, z = self.turn(p)
        return x * self.scale, -(y * self.UP + z * math.sqrt(1 - self.UP**2)) * self.scale

    def path(self, points, close="Z"):
        return "M" + "L".join("{:.1f} {:.1f}".format(*self.at(p)) for p in points) + close

    def loft(self, rings, line, tip=None):
        """A skin over cross-sections. The last stretch can have a colour of its own."""
        centre = lambda points: [sum(v) / len(points) for v in zip(*points)]
        faces = []
        for a, b in zip(rings, rings[1:]):
            colour = tip if b is rings[-1] else None
            faces += [([a[i - 1], a[i], b[i], b[i - 1]], centre(a + b), colour) for i in range(len(a))]
        middle = centre([p for ring in rings for p in ring])
        faces += [(rings[0], middle, None), (rings[-1], middle, tip)]

        up, toward = self.UP, math.sqrt(1 - self.UP**2)
        seen = []
        for points, inside, colour in faces:
            q = [self.turn(p) for p in points]
            m, n = centre(q), [0, 0, 0]
            for a, b in zip(q, q[1:] + q[:1]):  # Newell's method for the normal
                for i in range(3):
                    n[i] += (a[i - 2] - b[i - 2]) * (a[i - 1] + b[i - 1])
            size = math.hypot(*n)
            if size < 1e-9:
                continue
            if sum(a * (b - d) for a, b, d in zip(n, m, self.turn(inside))) < 0:
                size = -size
            n = [a / size for a in n]
            if n[2] * up <= n[1] * toward:
                continue  # faces away from the viewer
            light = max(0, sum(a * b for a, b in zip(n, self.LIGHT)))
            low, high = (mix(colour, "#101c2a", 0.45), mix(colour, "#ffffff", 0.12)) if colour else self.c["skin"]
            tone = mix(low, high, min(1, round((light * 1.12) ** 0.9 * 14) / 14))
            seen.append((m[2] * up - m[1] * toward, tone, self.path(points)))
        seen.sort(key=lambda face: face[0])
        edge = self.c["edge"]
        self.out.append(f'<path fill="{edge}" stroke="{edge}" stroke-width="{line}" d="{"".join(face[2] for face in seen)}"/>')
        for tone, run in itertools.groupby(seen, key=lambda face: face[1]):
            self.out.append(f'<path fill="{tone}" stroke="{tone}" stroke-width=".5" d="{"".join(face[2] for face in run)}"/>')

    def body(self, stations, sides, line):
        """Stations run from nose to tail: x, half the width, bottom, top."""
        bend = lambda v: math.copysign(abs(v) ** (2 / 2.3), v)  # a little squarer than an ellipse
        turns = [2 * math.pi * (i + 0.5) / sides for i in range(sides)]
        self.loft([
            [(x, w * bend(math.cos(a)), (low + high) / 2 + (high - low) / 2 * bend(math.sin(a))) for a in turns]
            for x, w, low, high in stations
        ], line)

    def wing(self, sections, up=(0, 1), tip=None):
        """Sections run from root to tip: the leading edge, chord and thickness, which points along `up` in y and z."""
        shape = [(0, 0), (0.06, 0.55), (0.3, 1), (0.62, 0.72), (1, 0.05), (0.6, -0.3), (0.2, -0.45)]
        self.loft([
            [(x - t * chord, y + h * thick * up[0], z + h * thick * up[1]) for t, h in shape]
            for (x, y, z), chord, thick in sections
        ], 2.38, tip)

    def seam(self, *points):
        self.out.append(f'<path fill="none" stroke="{self.c["edge"]}" stroke-width=".7" opacity=".5" d="{self.path(points, "")}"/>')

    def camera(self, p, r):
        (x, y), r, edge = self.at(p), r * self.scale, self.c["edge"]
        self.out.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" fill="{mix(self.c["skin"][0], edge, 0.45)}" stroke="{edge}" stroke-width=".6"/>'
            f'<circle cx="{x + r * 0.3:.1f}" cy="{y + r * 0.2:.1f}" r="{r * 0.46:.1f}" fill="{self.c["accent"]}"/>'
        )

    def propeller(self, p, r, blades):
        """Spins in the plane across the body."""
        (x, y), (ax, ay), (bx, by) = self.at(p), self.at((0, 1 / self.scale, 0)), self.at((0, 0, 1 / self.scale))
        turns, r, tone = [2 * math.pi * i / blades for i in range(blades)], r * self.scale, self.c["disc"]
        d = "".join(f"M0 0L{r * math.cos(a):.1f} {r * math.sin(a):.1f}" for a in turns)
        self.out.append(
            f'<g transform="matrix({ax:.3f} {ay:.3f} {bx:.3f} {by:.3f} {x:.1f} {y:.1f})">'
            f'<circle r="{r:.1f}" fill="{tone}" fill-opacity=".1" stroke="{tone}" stroke-width=".9" stroke-opacity=".7"/>'
            f'<path class="spin" fill="none" stroke="{tone}" stroke-width="1.7" d="{d}"/></g>'
        )

    def lamp(self, p):
        x, y = self.at(p)
        self.out.append(
            f'<g class="lamp" fill="#ff5a4d"><circle cx="{x:.1f}" cy="{y:.1f}" r="4.4" opacity=".28"/>'
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="1.7"/></g>'
        )


def reaper(theme, scale):
    """An unarmed MQ-9, drawn from the far side to the near side, with its camera at x = 0."""
    a, accent, eye = Aircraft(theme, scale), THEMES[theme]["accent"], (4, -0.05, -0.72)

    def wing(side, root):
        a.wing([
            ((0.75, side * root, -0.05), 1.75, 0.3), ((0.55, side * 3, 0.1), 1.45, 0.22),
            ((0.2, side * 8.9, 0.42), 0.86, 0.12), ((0.12, side * 10, 0.5), 0.72, 0.08),
        ], tip=accent)
        a.seam((-0.62, side * 1.2, 0.1), (-0.52, side * 8.8, 0.46))

    def tail(side):
        a.wing([
            ((-3.7, side * 0.2, 0.3), 1.35, 0.12), ((-4.35, side * 1.75, 1.75), 0.95, 0.08), ((-4.5, side * 2.1, 2.08), 0.85, 0.06),
        ], (-side * 0.7, 0.7), accent)

    a.propeller((-5.45, 0, 0.08), 1.5, 3)
    wing(1, 0.3)
    tail(1)
    a.wing([((-3.9, 0, -0.35), 1.1, 0.1), ((-4.6, 0, -1.45), 0.65, 0.06)], (-1, 0))
    a.camera(eye, 0.43)
    a.body([
        (5.45, 0.05, 0, 0.1), (5.3, 0.25, -0.22, 0.32), (5, 0.42, -0.36, 0.56), (4.5, 0.54, -0.46, 0.78), (3.8, 0.61, -0.52, 0.9),
        (3.1, 0.61, -0.54, 0.86), (2.3, 0.56, -0.54, 0.68), (1.5, 0.52, -0.53, 0.54), (0, 0.51, -0.52, 0.5), (-2, 0.51, -0.52, 0.5),
        (-3.4, 0.49, -0.48, 0.5), (-4.4, 0.42, -0.36, 0.46), (-5.1, 0.28, -0.18, 0.32), (-5.4, 0.12, -0.04, 0.18),
    ], 18, 2.55)
    a.body([(-1.7, 0.1, 0.4, 0.56), (-2, 0.24, 0.4, 0.84), (-2.9, 0.24, 0.4, 0.82), (-3.9, 0.1, 0.4, 0.56)], 10, 1.19)
    a.seam((2.6, -0.52, 0.33), (2.45, -0.25, 0.68), (2.45, 0.25, 0.68))
    tail(-1)
    wing(-1, 0.42)
    a.seam((-0.6, -5, 0.28), (-0.95, -5, 0.22))
    a.lamp((-4.9, -2.12, 2.1))
    return f'<g transform="translate({-a.at(eye)[0]:.1f} 0)">{"".join(a.out)}</g>'


# --------------------------------------------------------------------- panels

WIDE = {
    "w": 840, "h": 392, "pad": 36, "name": (46, 76), "text": (415, 92),
    "terrain": {"x": 82, "y": 325, "du": 22.4, "dv": 11.4, "shear": 8.4, "h": 176, "slab": 9},
    "scale": 9, "room": 35, "clearance": 46, "reach": 66, "label": 12.5,
}
NARROW = {
    "w": 400, "h": 420, "pad": 22, "name": (36, 60), "text": (335, 76),
    "terrain": {"x": 42, "y": 356, "du": 10.6, "dv": 10.4, "shear": 4.6, "h": 138, "slab": 8},
    "scale": 6.6, "room": 25, "clearance": 37, "reach": 84, "label": 12.5,
}


def svg(w, h, title, style, body):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img">'
        f"<title>{html.escape(title)}</title><style>{style}</style>{body}</svg>\n"
    )


def flight(route):
    """Keyframes for the aircraft, its pitch and the edge of the surveyed ground."""
    end_x, end_y = route[-1]
    move, wipe, pitch = "", "", ""
    for i, (x, y) in enumerate(route):
        p = i / (len(route) - 1)
        t = math.acos(1 - 2 * p) / math.pi * 100  # ease in and out
        move += f"{t:.1f}%{{transform:translate({x - end_x:.1f}px,{y - end_y:.1f}px)}}"
        wipe += f"{t:.1f}%{{transform:translateX({x - end_x:.1f}px)}}"
        if i % 3 == 0:
            (x1, y1), (x2, y2) = route[max(i - 3, 0)], route[min(i + 3, len(route) - 1)]
            slope = math.degrees(math.atan2(y2 - y1, x2 - x1)) * math.sqrt(math.sin(math.pi * p))  # level at both ends
            pitch += f"{t:.1f}%{{transform:rotate({slope * 0.55:.1f}deg)}}"
    return f"@keyframes fly{{{move}}}@keyframes wipe{{{wipe}}}@keyframes pitch{{{pitch}}}"


def hero(days, layout, theme):
    c, k = THEMES[theme], layout
    land = Terrain(days, k["terrain"])
    route = land.fit(k)
    (end_x, end_y), w, h = route[-1], k["w"], k["h"]
    ground = land.project(0, -land.PAD_V)[1]
    seconds = 5.5

    tints = ""
    for band, colour in enumerate(c["land"]):
        for shade in range(land.SHADES):
            t = shade / (land.SHADES - 1)
            dark, bright = ("#1c2a3a", "#ffffff") if theme == "light" else ("#071320", "#fff3d6")
            flat, depth = 12 / 14, 0.6 if theme == "light" else 0.45
            tone = mix(colour, dark, (flat - t) * depth) if t < flat else mix(colour, bright, (t - flat) * 1.6)
            tints += f".t{band}{shade:x}{{fill:{tone};stroke:{tone}}}"
    style = (
        "path{stroke-linejoin:round;stroke-linecap:round}"
        f".sky{{fill:{c['sky']}}}.ink{{fill:{c['ink']}}}.soft{{fill:{c['soft']}}}.side{{fill:{c['side']}}}"
        f"[class^=t]{{stroke-width:5}}{tints}"
        f".grid,.gd{{fill:none;stroke:{c['grid']};stroke-width:.8;opacity:.75}}.gd{{stroke-width:8}}"
        f".ct{{fill:none;stroke:{c['contour']};stroke-width:7;opacity:.55}}"
        f".route{{fill:none;stroke:{c['route']};stroke-width:2.2}}"
        f".spot{{fill:none;stroke:{c['ink']};stroke-width:1.1}}"
        f".beam{{fill:{c['scan']};opacity:0}}"
        "@media (prefers-reduced-motion:no-preference){"
        f".fly{{animation:fly {seconds}s linear .4s both}}.wipe{{animation:wipe {seconds}s linear .4s both}}"
        f".beam{{animation:fly {seconds}s linear .4s both,beam {seconds + 0.6}s linear .4s both}}.late{{animation:late .6s ease-out {seconds + 0.3}s both}}"
        f".pitch{{animation:pitch {seconds}s linear .4s both}}.bob{{animation:bob 4s ease-in-out 6.2s infinite}}"
        ".spin{animation:spin .5s linear infinite}.lamp{animation:lamp 1.6s linear infinite}}"
        "@keyframes spin{to{transform:rotate(360deg)}}@keyframes late{from{opacity:0}}"
        "@keyframes lamp{0%,12%,100%{opacity:1}20%,92%{opacity:.15}}"
        "@keyframes beam{0%,100%{opacity:0}8%,86%{opacity:.32}}"
        "@keyframes bob{50%{transform:translateY(-3px) rotate(-1.2deg)}}" + flight(route)
    )

    out = [f'<rect class="sky" width="{w}" height="{h}" rx="6"/>', land.slab()]
    out.append(f'<clipPath id="seen"><rect class="wipe" x="{end_x - 2 * w:.1f}" width="{2 * w}" height="{h}"/></clipPath>')
    late = f'<clipPath id="rest"><rect x="{end_x:.1f}" width="{w}" height="{h}"/></clipPath>'
    out.append(late + f'<g clip-path="url(#seen)">{land.mesh()}</g>')
    out.append('<g class="late" clip-path="url(#rest)"><use href="#m"/></g>')
    line = "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in route)
    out.append(f'<path class="route" clip-path="url(#seen)" d="{line}"/>')

    month = land.first.replace(day=1)
    while month <= land.today:
        n = max((month - land.first).days, 0) / 7
        x, y = land.project(n, -land.PAD_V)
        if month >= land.first and land.weeks - n > 1.5:
            out.append(f'<path class="spot" d="M{x:.1f} {y + k["terrain"]["slab"]:.1f}v6"/>')
            out.append(REGULAR.path(f"{month:%b}", x, y + k["terrain"]["slab"] + 20, k["label"], "soft", "middle"))
        month = (month + dt.timedelta(days=32)).replace(day=1)

    out.append(BOLD.path(NAME, k["pad"], k["name"][1], k["name"][0], "ink"))
    reach = ground - end_y
    out.append(
        f'<clipPath id="air"><rect width="{w}" height="{ground:.1f}"/></clipPath>'
        f'<g clip-path="url(#air)"><path class="fly beam" d="M{end_x:.1f} {end_y + 6:.1f}l{-reach * 0.14:.1f} {reach:.1f}h{reach * 0.28:.1f}z"/></g>'
        f'<g class="fly"><g transform="translate({end_x:.1f} {end_y:.1f})">'
        f'<g class="bob"><g class="pitch">{reaper(theme, k["scale"])}</g></g></g></g>'
    )
    return svg(w, h, HERO_ALT, style, "".join(out))


SCOPE_WIDE = {
    "w": 840, "h": 384, "scope": (206, 194), "stack": (512, 280), "tall": 140, "label": 644, "line": (420, 352, "start"),
}
SCOPE_NARROW = {
    "w": 400, "h": 700, "scope": (200, 192), "stack": (114, 606), "tall": 150, "label": 230, "line": (200, 672, "middle"),
}


def activity(data, layout, theme):
    """Every year since SINCE as a radar scope that a drone circles, and a core sample of the kinds of work."""
    c, k = THEMES[theme], layout
    style = (
        "path{stroke-linejoin:round;stroke-linecap:round}"
        f".sky{{fill:{c['sky']}}}.ink{{fill:{c['ink']}}}.soft{{fill:{c['soft']}}}.blank{{fill:{c['blank']}}}"
        + "".join(f".h{i}{{fill:{tone}}}" for i, tone in enumerate(c["heat"]))
        + f".sweep{{fill:{c['scan']}}}.edge{{stroke:{c['scan']};stroke-width:1.8}}"
        f".grid{{fill:none;stroke:{c['ink']};stroke-width:.7;opacity:.22}}.spot{{fill:none;stroke:{c['ink']};stroke-width:1.1}}"
        + drone_style(c, 0.62)
    )
    scope, scope_motion = radar(data["days"], *k["scope"])
    core, core_motion = core_sample(shares(data), k, theme)
    x, y, anchor = k["line"]
    line = REGULAR.path(f"Active on {recent(data)} of the last 30 days", x, y, 14, "soft", anchor)
    body = f'<rect class="sky" width="{k["w"]}" height="{k["h"]}" rx="6"/>{scope}{core}{line}'
    motion = f"@media (prefers-reduced-motion:no-preference){{{scope_motion}{core_motion}}}"
    return svg(k["w"], k["h"], activity_alt(data), style + motion, body)


def radar(days, cx, cy):
    """Each ring is a year, with the newest outermost. Its weeks run clockwise from January at the top."""
    today = dt.date.fromisoformat(max(days))
    years = range(SINCE, today.year + 1)
    inner, outer, gap, lap = 64, 138, 26, 9  # pixels, pixels, degrees, seconds
    step = (outer - inner) / len(years)
    turn = (360 - gap) / 52

    def at(angle, r):
        a = math.radians(angle)
        return f"{cx + r * math.sin(a):.1f} {cy - r * math.cos(a):.1f}"

    def week_of(date):
        return min(51, (date.timetuple().tm_yday - 1) // 7)  # the last week takes the one or two days left over

    weeks = {(year, week): 0 for year in years for week in range(52)}
    for date, count in days.items():
        weeks[int(date[:4]), week_of(dt.date.fromisoformat(date))] += count
    busiest = max(max(weeks.values()), 1)

    past, ahead, lit = "", "", ""
    for (year, week), count in weeks.items():
        start, end = gap / 2 + week * turn, gap / 2 + (week + 1) * turn
        r2 = outer - (today.year - year) * step
        r1 = r2 - step + 1.8
        t1, t2 = math.degrees(0.7 / r1), math.degrees(0.7 / r2)
        d = (
            f"M{at(start + t2, r2)}A{r2:.1f} {r2:.1f} 0 0 1 {at(end - t2, r2)}"
            f"L{at(end - t1, r1)}A{r1:.1f} {r1:.1f} 0 0 0 {at(start + t1, r1)}Z"
        )
        if (year, week) > (today.year, week_of(today)):
            ahead += d
        else:
            past += d
        if count:
            lit += f'<path class="h{min(4, int(math.sqrt(count / busiest) * 5))} w{week}" d="{d}"/>'
    out = [f'<path class="blank" d="{past}"/><path class="blank" opacity=".45" d="{ahead}"/>{lit}']

    for year in years:
        size = min(10, step * 0.8)
        y = cy - outer + (today.year - year + 0.5) * step
        out.append(REGULAR.path(str(year), cx, y + size * 0.36, size, "soft", "middle"))
    for month in range(12):
        angle = math.radians(gap / 2 + (month + 0.5) * (360 - gap) / 12)
        x, y = cx + (outer + 19) * math.sin(angle), cy - (outer + 17) * math.cos(angle)
        out.append(REGULAR.path(f"{dt.date(2000, month + 1, 1):%b}", x, y + 4, 11.5, "soft", "middle"))
    out.append(BOLD.path(f"{sum(weeks.values()):,}", cx, cy + 4, 34, "ink", "middle"))
    out.append(REGULAR.path("contributions", cx, cy + 22, 11.5, "soft", "middle"))
    out.append(REGULAR.path(f"since {SINCE}", cx, cy + 37, 11.5, "soft", "middle"))

    trail = "".join(
        f'<path class="sweep" opacity="{0.34 * (1 - i / 16) ** 1.6:.3f}" d="M{at(-3 * i, inner)}L{at(-3 * i, outer)}'
        f'A{outer:.1f} {outer:.1f} 0 0 0 {at(-3 * i - 3, outer)}L{at(-3 * i - 3, inner)}Z"/>'
        for i in range(16)
    )
    out.append(
        f'<g class="lap">{trail}<path class="edge" d="M{at(0, inner)}L{at(0, outer)}"/>'
        f'<g transform="translate({cx} {cy - outer - 4:.1f})"><g class="level">{drone(12)}</g></g></g>'
    )
    motion = (
        f".lap{{transform-origin:{cx}px {cy}px;animation:spin {lap}s linear infinite}}.level{{animation:back {lap}s linear infinite}}"
        f'[class*=" w"]{{animation:hide .01s both,ping {lap}s linear infinite}}'
        ".a{animation:spin .5s linear infinite}.b{animation:spin .5s linear infinite reverse}"
        + "".join(f".w{week}{{animation-delay:{(gap / 2 + (week + 0.5) * turn) / 360 * lap:.2f}s!important}}" for week in range(52))
        + "}@keyframes spin{to{transform:rotate(360deg)}}@keyframes back{to{transform:rotate(-360deg)}}"
        "@keyframes hide{from{opacity:0}}@keyframes ping{from{opacity:1}to{opacity:.55}}"
        "@media (prefers-reduced-motion:no-preference){"
    )
    return "".join(out), motion


def core_sample(mixture, k, theme):
    """One block for each kind of work, as thick as its share."""
    c = THEMES[theme]
    dark = "#1c2a3a" if theme == "light" else "#071320"
    x, y = k["stack"]
    half, deep = 92, 38
    out = []
    kinds = [(name, share, tint) for (name, share), tint in zip(mixture.items(), c["core"]) if share]
    column = k["label"] + 10 + max((BOLD.width(f"{share}%", 21) for _, share, _ in kinds), default=0)
    level = 1e9
    for i, (name, share, tint) in enumerate(kinds):
        tall = k["tall"] * share / 100
        top = y - tall
        middle = top + tall / 2
        level = min(middle, level - 25)  # keeps the labels of thin blocks apart
        grid = "".join(
            f"M{x - half + half * t:.1f} {top - deep * t:.1f}l{half} {deep}M{x + half - half * t:.1f} {top - deep * t:.1f}l{-half} {deep}"
            for t in (0.25, 0.5, 0.75)
        )
        out.append(
            f'<g class="drop d{i}">'
            f'<path fill="{mix(tint, dark, 0.3)}" d="M{x - half} {top:.1f}l{half} {deep}v{tall:.1f}l{-half} {-deep}z"/>'
            f'<path fill="{mix(tint, dark, 0.14)}" d="M{x + half} {top:.1f}l{-half} {deep}v{tall:.1f}l{half} {-deep}z"/>'
            f'<path fill="{tint}" d="M{x} {top - deep:.1f}l{half} {deep}l{-half} {deep}l{-half} {-deep}z"/>'
            f'<path class="grid" d="{grid}"/></g>'
            f'<g class="late d{i}"><path class="spot" d="M{x + half + 5} {middle:.1f}L{k["label"] - 9} {level:.1f}"/>'
            + BOLD.path(f"{share}%", k["label"], level + 7, 21, "ink")
            + REGULAR.path(name, column, level + 6, 14.5, "soft") + "</g>"
        )
        y = top - 11
    motion = (
        ".drop{animation:drop .7s cubic-bezier(.3,1.3,.6,1) both}.late{animation:late .5s ease-out both}"
        + "".join(f".drop.d{i}{{animation-delay:{0.5 + 0.28 * i:.2f}s}}.late.d{i}{{animation-delay:{0.9 + 0.28 * i:.2f}s}}" for i in range(len(kinds)))
        + "}@keyframes drop{from{opacity:0;transform:translateY(-46px)}}@keyframes late{from{opacity:0}}"
        "@media (prefers-reduced-motion:no-preference){"
    )
    return "".join(out), motion


def recent(data):
    return sum(1 for date in sorted(data["days"])[-30:] if data["days"][date])


def shares(data):
    """The mix of work since SINCE, with each year weighing as much as it has contributions. Adds up to 100."""
    weight = {year: sum(n for date, n in data["days"].items() if date.startswith(year)) for year in data["mix"]}
    parts = {kind: sum(mixture.get(kind, 0) * weight[year] for year, mixture in data["mix"].items()) for kind in KINDS}
    whole = sum(parts.values())
    if not whole:
        return dict.fromkeys(KINDS, 0)
    exact = {kind: 100 * part / whole for kind, part in parts.items()}
    rounded = {kind: int(share) for kind, share in exact.items()}
    for kind in sorted(KINDS, key=lambda kind: rounded[kind] - exact[kind])[:100 - sum(rounded.values())]:
        rounded[kind] += 1
    return rounded


def activity_alt(data):
    mixture = ", ".join(f"{share}% {name.lower()}" for name, share in shares(data).items() if share)
    return f"{sum(data['days'].values()):,} contributions since {SINCE}: {mixture}. Active on {recent(data)} of the last 30 days."


# Drawn on a 34 by 34 grid. "opl" is the blue line; "onl" and "on" are the magenta line and fill.
ICONS = {
    name: "".join(f'<path class="{css}" d="{d}"/>' for css, d in parts)
    for name, parts in {
        "flight": [("on", "M17 4l12 6-12 6-12-6z"), ("onl", "M17 4l12 6-12 6-12-6z"), ("opl", "M5 17l12 6 12-6M5 24l12 6 12-6")],
        "firmware": [("opl", "M17 4l12 6-12 6-12-6zM5 24l12 6 12-6"), ("onl", "M5 17l12 6 12-6")],
        "tools": [("opl", "M17 4l12 6-12 6-12-6zM5 17l12 6 12-6"), ("onl", "M5 24l12 6 12-6")],
        "person": [("opl", "M3 10V3h7M24 3h7v7M31 24v7h-7M10 31H3v-7"),
                   ("on", "M17 8.300a3.200 3.200 0 1 0 .01 0zM11 25c0-5 2-8 6-8s6 3 6 8z")],
        "shield": [("opl", "M17 3l12 4v9c0 8-5 13-12 15C10 29 5 24 5 16V7z"), ("onl", "M14 12.500l-4 4 4 4M20 12.500l4 4-4 4")],
        "beam": [("opl", "M4 10v14M30 10v14"), ("onl", "M8 17h3M23 17h3"), ("on", "M17 12.500a4.500 4.500 0 1 0 .01 0z")],
        "classify": [("opl", "M5 4v26h25M11.500 10v.01M17 8v.01M13 16v.01"), ("onl", "M10 25L27 8M22 24v.01M27 21v.01M27 15v.01")],
        "article": [("opl", "M22 12V4H6v26h9M11 10h6M11 16h3"), ("onl", "M21.500 16.500a5 5 0 1 0 .01 0zM25.300 25.200L30 30")],
        "chip": [("opl", "M10 10h14v14H10zM14 10V4M20 10V4M14 30v-6M20 30v-6M10 14H4M10 20H4M30 14h-6M30 20h-6"),
                 ("on", "M14.500 14.500h5v5h-5z")],
        "speech": [("opl", "M4 5h26v19H16l-6 6v-6H4z"), ("onl", "M11 12.500v4M17 10v9M23 12.500v4")],
        "bell": [("opl", "M8 25v-9a9 9 0 0 1 9-9M26 16v9M5 25h24M14.500 30h5"), ("on", "M25 4.500a4.200 4.200 0 1 0 .01 0z")],
        "bars": [("opl", "M5 4v26M10 8h12M10 26h9"), ("onl", "M10 17h19")],
        "photo": [("opl", "M4 6h26v22H4zM8.500 23.500l6-8 5 6 2.500-3 4 5"), ("on", "M23.500 10a2.500 2.500 0 1 0 .01 0z")],
        "trend": [("opl", "M5 5h14M5 11h8"), ("onl", "M5 29l8-8 6 5 10-12M22.500 14H29v6.500")],
        "phones": [("opl", "M4 5h9v24H4zM21 5h9v24h-9z"), ("onl", "M8.500 13h16M22 10.500l2.500 2.500-2.500 2.500M25.500 21h-16M12 18.500L9.500 21l2.500 2.500")],
    }.items()
}


def row_alt(item):
    return f"{item['name']}. {item['text']}" + (f" {item['side']}." if "side" in item else "")


def row(item, narrow, theme):
    c = THEMES[theme]
    style = (
        f".ink{{fill:{c['rowink']}}}.soft{{fill:{c['rowsoft']}}}.on{{fill:{c['route']}}}"
        f".onl{{fill:none;stroke:{c['route']};stroke-width:2.200;stroke-linecap:round}}"
        f".opl{{fill:none;stroke:{c['open']};stroke-width:2.200;stroke-linecap:round;stroke-linejoin:round}}"
    )
    title = row_alt(item)
    if narrow:
        lines = REGULAR.wrap(item["text"], 15.5, 336)
        body = f'<g transform="translate(2 8)">{ICONS[item["icon"]]}</g>'
        body += BOLD.path(item["name"], 52, 25, 17, "ink")
        body += "".join(REGULAR.path(t, 52, 48 + i * 21, 15.5, "soft") for i, t in enumerate(lines))
        if "side" in item:
            body += REGULAR.path(item["side"], 52, 49 + len(lines) * 21, 14, "soft")
        return svg(400, (60 if "side" in item else 39) + len(lines) * 21, title, style, body)
    lines = REGULAR.wrap(item["text"], 14.5, 700)
    body = f'<g transform="translate(4 9)">{ICONS[item["icon"]]}</g>'
    body += BOLD.path(item["name"], 58, 23, 16.5, "ink") + "".join(REGULAR.path(t, 58, 44 + i * 20, 14.5, "soft") for i, t in enumerate(lines))
    if "side" in item:
        body += REGULAR.path(item["side"], 834, 23, 14, "soft", "end")
    return svg(840, 34 + len(lines) * 20, title, style, body)


# --------------------------------------------------------------------- readme


def picture(slug, alt):
    base = f"panels/{slug}"
    return (
        "<picture>"
        f'<source media="(prefers-color-scheme: dark) and (max-width: 600px)" srcset="{base}-dark-narrow.svg">'
        f'<source media="(prefers-color-scheme: dark)" srcset="{base}-dark.svg">'
        f'<source media="(max-width: 600px)" srcset="{base}-light-narrow.svg">'
        f'<img src="{base}-light.svg" width="100%" alt="{html.escape(alt)}">'
        "</picture>"
    )


def preview(readme):
    """A local page that shows the README in each theme and at phone width."""
    body = re.sub(r"<!--.*?-->", "", readme)
    body = re.sub(r"^### (.+)$", r"<h3>\1</h3>", body, flags=re.M)
    body = re.sub(r"<picture>.*?<img src=\"(.*?)-light\.svg\"", r'<img data-base="\1"', body).replace("</picture>", "")
    body = re.sub(r"(<a .*?</a>)", r"<p>\1</p>", body)
    return """<!DOCTYPE html><meta charset="utf-8"><title>Profile preview</title><style>
body{margin:0;font:16px/1.5 -apple-system,"Segoe UI",sans-serif;background:var(--bg);color:var(--ink)}
body.light{--bg:#fff;--ink:#1f2328;--line:#d1d9e0}body.dark{--bg:#0d1117;--ink:#f0f6fc;--line:#3d444d}
nav{display:flex;gap:8px;justify-content:center;padding:16px}
button{font:inherit;padding:6px 14px;border:1px solid var(--line);border-radius:6px;background:none;color:inherit;cursor:pointer}
button[aria-pressed=true]{background:var(--ink);color:var(--bg)}
main{box-sizing:border-box;max-width:896px;margin:8px auto 48px;padding:24px;border:1px solid var(--line);border-radius:6px}
body.phone main{max-width:390px;padding:16px}h3{font-size:20px;margin:24px 0 16px}p{margin:0 0 16px}img{display:block}
</style><body class="light"><nav><button data-set="light">Light</button><button data-set="dark">Dark</button>
<button data-set="desktop">Desktop</button><button data-set="phone">Phone</button><button id="replay">Replay</button></nav><main>""" + body + """</main><script>
const on={theme:matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light",size:"desktop"};
function draw(){document.body.className=on.theme+" "+on.size;
document.querySelectorAll("[data-set]").forEach(b=>b.setAttribute("aria-pressed",Object.values(on).includes(b.dataset.set)));
document.querySelectorAll("img").forEach(i=>{i.src=i.dataset.base+"-"+on.theme+(on.size=="phone"?"-narrow":"")+".svg?"+Date.now()})}
document.querySelectorAll("[data-set]").forEach(b=>b.onclick=()=>{on[/light|dark/.test(b.dataset.set)?"theme":"size"]=b.dataset.set;draw()});
document.getElementById("replay").onclick=draw;draw()</script>
"""


def main():
    data = load("--offline" in sys.argv)
    days = last_weeks(data["days"], WEEKS)
    changes = [c for c in OPEN_SOURCE if not data[c["slug"]]]
    PANELS.mkdir(exist_ok=True)
    files = {}
    for theme in THEMES:
        files[f"hero-{theme}.svg"] = hero(days, WIDE, theme)
        files[f"hero-{theme}-narrow.svg"] = hero(days, NARROW, theme)
        files[f"activity-{theme}.svg"] = activity(data, SCOPE_WIDE, theme)
        files[f"activity-{theme}-narrow.svg"] = activity(data, SCOPE_NARROW, theme)
        for item in changes + FEATURED:
            files[f"{item['slug']}-{theme}.svg"] = row(item, False, theme)
            files[f"{item['slug']}-{theme}-narrow.svg"] = row(item, True, theme)
    for name, text in files.items():
        (PANELS / name).write_text(text)
    for old in PANELS.glob("*.svg"):
        if old.name not in files:
            old.unlink()

    link = lambda item: f'<a href="{item["url"]}">{picture(item["slug"], row_alt(item))}</a>'
    top = f'<a href="https://github.com/{LOGIN}">{picture("hero", HERO_ALT)}</a>'
    scope = f'<a href="https://github.com/{LOGIN}">{picture("activity", activity_alt(data))}</a>'
    readme = "\n\n".join([
        "<!-- Written by build.py. Edit that file, not this one. -->",
        top, *(["### Open source contributions"] if changes else []), *map(link, changes), "### Activity", scope, "### Public projects", *map(link, FEATURED),
    ]) + "\n"
    (ROOT / "README.md").write_text(readme)
    if "--preview" in sys.argv:
        (ROOT / "preview.html").write_text(preview(readme))
    print(f"{len(files)} panels, {sum(map(len, files.values())) // 1024} KB")


if __name__ == "__main__":
    main()
