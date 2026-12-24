#!/usr/bin/env python3
"""Draws the panels in README.md from live GitHub and Gerrit data.

    GITHUB_TOKEN=$(gh auth token) python3 build.py            # fetch, then draw
    python3 build.py --offline                                # redraw from data.json
    python3 build.py --offline --preview                      # also write preview.html

Text is drawn as outlines, so it looks the same on every computer.
"""
import datetime as dt
import html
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

# "scan" is the drone's radar sweep, "heat" runs from quiet to busy weeks, and
# "core" has one colour for each of KINDS.
THEMES = {
    "light": {
        "sky": "#dcebf3", "ink": "#14304a", "soft": "#48647c", "route": "#b0125f", "open": "#1f6aa8",
        "body": "#ffffff", "accent": "#e0601a", "scan": "#08682f", "blank": "#c6dbe7",
        "heat": ["#93bf86", "#d8bf4f", "#d98f45", "#ae5b36", "#74321f"],
        "core": ["#c3dcb8", "#eccb7f", "#c17f4c", "#9d5f40"], "rowink": "#14304a", "rowsoft": "#48647c",
    },
    "dark": {
        "sky": "#12283d", "ink": "#e6f0f6", "soft": "#9db6c8", "route": "#ff5fa8", "open": "#6db6ee",
        "body": "#12283d", "accent": "#ff9d4d", "scan": "#5fdc98", "blank": "#1d3a53",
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


def mix(a, b, t):
    pair = zip(*[[int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in (a, b)])
    return "#" + "".join(f"{round(p + (q - p) * t):02x}" for p, q in pair)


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


# --------------------------------------------------------------------- panels


def svg(w, h, title, style, body):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img">'
        f"<title>{html.escape(title)}</title><style>{style}</style>{body}</svg>\n"
    )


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
    changes = [c for c in OPEN_SOURCE if not data[c["slug"]]]
    PANELS.mkdir(exist_ok=True)
    files = {}
    for theme in THEMES:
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
    top = f'<a href="https://github.com/{LOGIN}">{picture("activity", activity_alt(data))}</a>'
    readme = "\n\n".join([
        "<!-- Written by build.py. Edit that file, not this one. -->",
        top, *(["### Open source contributions"] if changes else []), *map(link, changes), "### Public projects", *map(link, FEATURED),
    ]) + "\n"
    (ROOT / "README.md").write_text(readme)
    if "--preview" in sys.argv:
        (ROOT / "preview.html").write_text(preview(readme))
    print(f"{len(files)} panels, {sum(map(len, files.values())) // 1024} KB")


if __name__ == "__main__":
    main()
