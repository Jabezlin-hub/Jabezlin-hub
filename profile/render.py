#!/usr/bin/env python3
"""Render the animated SVG cards for the GitHub profile README.

    python profile/render.py            # live data (needs GITHUB_TOKEN), else cached, else sample
    STATIC=1 python profile/render.py   # final frame only, no animation

Every card is self-contained so it works inside GitHub's image sandbox: no
JavaScript, one inline <style> block (CSS keyframes) plus SMIL where CSS can't
do the job, fonts subset to the exact characters used and embedded as base64
WOFF, text measured from the fonts' hmtx tables.
"""
from __future__ import annotations

import base64
import datetime as dt
import io
import json
import math
import os
import random
import re
import urllib.request
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
CARDS = ROOT / "cards"
FONTS = ROOT / "fonts"
STATIC = os.environ.get("STATIC") == "1"
TOKEN = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")

CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
ICONS = json.loads((ROOT / "icons.json").read_text(encoding="utf-8"))
USER = CFG["username"]

# ── palette ────────────────────────────────────────────────────────────────
BG, BORDER = "#0F1012", "#26292E"
TEXT, MUTED = "#F3EEE8", "#A29C94"
TANG, BUTTER, SAGE, BLUSH = "#FF8A3D", "#FFD45C", "#8FD694", "#FF9EB1"
INK = "#1A140E"  # dark text on solid colour cards
PANEL = "#17191C"
HEAT = ["#1C1E22", "#2E4429", "#4C7A38", "#8FD694", "#FFD45C", "#FF8A3D"]
ACCENTS = [TANG, BUTTER, SAGE, BLUSH]
W, HALF = 1280, 630


def esc(s: str) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def f(x: float) -> str:
    """Compact number formatting for SVG attributes."""
    s = f"{x:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def mix(c1: str, c2: str, t: float) -> str:
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(a[i] + (b[i] - a[i]) * t):02X}" for i in range(3))


def lum(hexc: str) -> float:
    r, g, b = (int(hexc[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def logo_color(slug: str) -> str:
    """Brand colour, darkened when it would vanish on a cream ball."""
    c = "#" + ICONS[slug]["hex"]
    while lum(c) > 0.55:
        c = mix(c, "#000000", 0.18)
    return c


# ── fonts ──────────────────────────────────────────────────────────────────
class Font:
    def __init__(self, key: str, file: str):
        self.key, self.path = key, FONTS / file
        tt = TTFont(self.path)
        self.upem = tt["head"].unitsPerEm
        self.cmap = tt.getBestCmap()
        self.hmtx = tt["hmtx"].metrics

    def width(self, text: str, size: float) -> float:
        total = 0
        for ch in text:
            g = self.cmap.get(ord(ch))
            total += self.hmtx[g][0] if g else self.upem * 0.5
        return total * size / self.upem


FONT = {
    "b5": Font("b5", "bricolage-grotesque-latin-500-normal.woff"),
    "b7": Font("b7", "bricolage-grotesque-latin-700-normal.woff"),
    "b8": Font("b8", "bricolage-grotesque-latin-800-normal.woff"),
    "m": Font("m", "fragment-mono-latin-400-normal.woff"),
}
_subset_cache: dict = {}


def font_face(key: str, chars: set, family: str) -> str:
    text = "".join(sorted(chars))
    ck = (key, text)
    if ck not in _subset_cache:
        tt = TTFont(FONT[key].path)
        opts = subset.Options()
        opts.flavor = "woff"
        opts.layout_features = ["kern"]
        opts.name_IDs = []
        opts.hinting = False
        opts.notdef_outline = True
        sub = subset.Subsetter(opts)
        sub.populate(text=text)
        sub.subset(tt)
        buf = io.BytesIO()
        tt.flavor = "woff"
        tt.save(buf)
        _subset_cache[ck] = base64.b64encode(buf.getvalue()).decode()
    return (f"@font-face{{font-family:'{family}';src:url(data:font/woff;base64,"
            f"{_subset_cache[ck]}) format('woff')}}")


# ── card builder ───────────────────────────────────────────────────────────
class Card:
    def __init__(self, name: str, w: int, h: int, title: str):
        self.name, self.w, self.h, self.title = name, w, h, title
        self.defs: list[str] = []
        self.body: list[str] = []
        self.css: list[str] = ["text{white-space:pre}"]  # always-on CSS (layout)
        self.anim: list[str] = []     # animation CSS, dropped when STATIC
        self.used = {k: set() for k in FONT}
        self.uid = 0

    def id(self, p="i"):
        self.uid += 1
        return f"{p}{self.uid}"

    def add(self, s: str):
        self.body.append(s)

    def a(self, css: str):
        if not STATIC:
            self.anim.append(css)

    def smil(self, s: str) -> str:
        return "" if STATIC else s

    def text(self, x, y, s, font="m", size=16, fill=TEXT, anchor="start", extra="", cls=""):
        self.used[font].update(s)
        c = f' class="{cls}"' if cls else ""
        a = "" if anchor == "start" else f' text-anchor="{anchor}"'
        return (f'<text x="{f(x)}" y="{f(y)}" font-family="{self.fam(font)}" font-size="{f(size)}" '
                f'fill="{fill}"{a}{c}{extra}>{esc(s)}</text>')

    def fam(self, key):
        # unique per card: browsers share one font cache across every SVG on a page
        return f"{key.upper()}-{self.name}"

    def tw(self, s, font="m", size=16):
        return FONT[font].width(s, size)

    def render(self) -> str:
        faces = "".join(font_face(k, v, self.fam(k)) for k, v in self.used.items() if v)
        rm = "@media (prefers-reduced-motion:reduce){*{animation:none!important}.smil{display:none}.rm{display:inline!important}}"
        style = faces + "".join(self.css) + ("" if STATIC else "".join(self.anim) + rm)
        if STATIC:
            style += ".rm{display:none}"
        else:
            style += ".rm{display:none}"
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
                f'viewBox="0 0 {self.w} {self.h}" role="img" aria-label="{esc(self.title)}">'
                f"<title>{esc(self.title)}</title><style>{style}</style>"
                f"<defs>{''.join(self.defs)}</defs>"
                f'<rect x="0.5" y="0.5" width="{self.w - 1}" height="{self.h - 1}" rx="18" '
                f'fill="{BG}" stroke="{BORDER}"/>' + "".join(self.body) + "</svg>")

    def save(self):
        CARDS.mkdir(parents=True, exist_ok=True)
        (CARDS / f"{self.name}.svg").write_text(self.render(), encoding="utf-8")


def icon(slug, x, y, size, fill=None, extra=""):
    """Brand logo from simple-icons (24x24 viewBox), centred on x, y."""
    p = ICONS[slug]["path"]
    s = size / 24
    col = fill or "#" + ICONS[slug]["hex"]
    return (f'<path d="{p}" fill="{col}" transform="translate({f(x - size / 2)} {f(y - size / 2)}) '
            f'scale({f(s)})"{extra}/>')


def chip_label(card: Card, label: str):
    """Small 'SAMPLE DATA' / 'as of' marker in a card's top-right corner."""
    if not label:
        return
    w = card.tw(label, "m", 11) + 20
    card.add(f'<rect x="{f(card.w - w - 18)}" y="16" width="{f(w)}" height="22" rx="11" fill="{PANEL}" stroke="{BORDER}"/>')
    card.add(card.text(card.w - w / 2 - 18, 31, label, "m", 11, BUTTER if "SAMPLE" in label else MUTED, "middle"))


def card_title(card: Card, x, y, title, sub=""):
    card.add(card.text(x, y, title, "b7", 22, TEXT))
    if sub:
        card.add(card.text(x + card.tw(title, "b7", 22) + 12, y, sub, "m", 13, MUTED))


# ── data ───────────────────────────────────────────────────────────────────
GQL = """query($login:String!){user(login:$login){name login avatarUrl createdAt
followers{totalCount} pullRequests{totalCount} issues{totalCount}
repositoriesContributedTo(contributionTypes:[COMMIT,PULL_REQUEST,ISSUE,REPOSITORY]){totalCount}
repositories(ownerAffiliations:OWNER,isFork:false,first:100,privacy:PUBLIC){totalCount
 nodes{stargazerCount languages(first:12,orderBy:{field:SIZE,direction:DESC}){edges{size node{name}}}}}
contributionsCollection{totalCommitContributions restrictedContributionsCount
 contributionCalendar{totalContributions weeks{contributionDays{date contributionCount}}}}}}"""


def http(url, data=None, headers=None, timeout=30):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": "profile-cards", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def fetch_live() -> dict:
    body = json.dumps({"query": GQL, "variables": {"login": USER}}).encode()
    raw = json.loads(http("https://api.github.com/graphql", body,
                          {"Authorization": f"bearer {TOKEN}", "Content-Type": "application/json"}))
    if raw.get("errors"):
        raise RuntimeError(raw["errors"])
    u = raw["data"]["user"]
    langs: dict = {}
    stars = 0
    for n in u["repositories"]["nodes"]:
        stars += n["stargazerCount"]
        for e in n["languages"]["edges"]:
            langs[e["node"]["name"]] = langs.get(e["node"]["name"], 0) + e["size"]
    cc = u["contributionsCollection"]
    days = [{"date": d["date"], "count": d["contributionCount"]}
            for w in cc["contributionCalendar"]["weeks"] for d in w["contributionDays"]]
    data = {
        "source": "live", "fetched_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "login": u["login"], "name": u["name"] or u["login"], "followers": u["followers"]["totalCount"],
        "public_repos": u["repositories"]["totalCount"], "created_at": u["createdAt"], "stars": stars,
        "commits": cc["totalCommitContributions"] + cc["restrictedContributionsCount"],
        "prs": u["pullRequests"]["totalCount"], "issues": u["issues"]["totalCount"],
        "contributed_to": u["repositoriesContributedTo"]["totalCount"],
        "total_contributions": cc["contributionCalendar"]["totalContributions"],
        "languages": langs, "days": days, "avatar_url": u["avatarUrl"],
    }
    try:
        data["achievements"] = fetch_achievements()
    except Exception as e:  # keep the cached list if GitHub's HTML changes
        print("achievements:", e)
    return data


def fetch_achievements() -> list:
    html = http(f"https://github.com/{USER}?tab=achievements").decode("utf-8", "ignore")
    out, seen = [], set()
    for m in re.finditer(r'alt="Achievement: ([^"]+)"', html):
        name = m.group(1).strip()
        if name in seen:
            continue
        seen.add(name)
        tail = html[m.end():m.end() + 1500]
        t = re.search(r'achievement-tier-label[^>]*>\s*x(\d)', tail)
        out.append({"slug": re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-"), "name": name,
                    "tier": int(t.group(1)) if t else 1})
    if not out:
        raise RuntimeError("no achievements found in page")
    return out


def sample_data() -> dict:
    rnd = random.Random(7)
    end = dt.date.today()
    start = end - dt.timedelta(days=(end.weekday() + 1) % 7 + 52 * 7)
    days = [{"date": str(start + dt.timedelta(i)),
             "count": max(0, int(rnd.gauss(3, 3))) if rnd.random() > .3 else 0}
            for i in range((end - start).days + 1)]
    return {"source": "sample", "login": USER, "name": CFG["name"], "followers": 42, "public_repos": 18,
            "created_at": "2023-01-01T00:00:00Z", "stars": 120, "commits": 640, "prs": 35, "issues": 12,
            "contributed_to": 9, "total_contributions": sum(d["count"] for d in days),
            "languages": {"Python": 50000, "TypeScript": 40000, "Dart": 20000, "JavaScript": 9000},
            "achievements": [{"slug": "pull-shark", "name": "Pull Shark", "tier": 2},
                             {"slug": "yolo", "name": "YOLO", "tier": 1}], "days": days}


def load_data() -> dict:
    cache = ROOT / "data.json"
    if TOKEN:
        try:
            d = fetch_live()
            prev = json.loads(cache.read_text()) if cache.exists() else {}
            d.setdefault("achievements", prev.get("achievements", []))
            cache.write_text(json.dumps(d, indent=1))
            return d
        except Exception as e:
            print("live fetch failed, using cache:", e)
    if cache.exists():
        return json.loads(cache.read_text())
    return sample_data()


def load_avatar(data) -> Image.Image:
    cache = ROOT / "avatar_cache.png"
    if TOKEN:
        try:
            url = data.get("avatar_url") or f"https://avatars.githubusercontent.com/{USER}"
            raw = http(url + ("&" if "?" in url else "?") + "s=240")
            img = Image.open(io.BytesIO(raw)).convert("RGB")
            img.save(cache)
            return img
        except Exception as e:
            print("avatar fetch failed:", e)
    if cache.exists():
        return Image.open(cache).convert("RGB")
    img = Image.new("RGB", (160, 160), "#2A2D33")  # labelled sample: plain initials disc
    ImageDraw.Draw(img).ellipse((20, 20, 140, 140), fill=TANG)
    return img


def label_for(data) -> str:
    if data["source"] == "sample":
        return "SAMPLE DATA"
    d = dt.datetime.strptime(data["fetched_at"][:10], "%Y-%m-%d").date()
    return f"as of {d.strftime('%b')} {d.day}, {d.year}"


def weeks_of(days):
    """Group days into Sunday-first week columns."""
    cols, cur = [], []
    for d in days:
        wd = (dt.date.fromisoformat(d["date"]).weekday() + 1) % 7
        if wd == 0 and cur:
            cols.append(cur)
            cur = []
        cur.append((wd, d))
    if cur:
        cols.append(cur)
    return cols


def level(count, mx):
    if count <= 0:
        return 0
    q = count / max(mx, 1)
    return 1 if q <= .25 else 2 if q <= .5 else 3 if q <= .75 else 4 if q < 1 else 5


def streaks(days):
    today = dt.date.fromisoformat(days[-1]["date"])
    counts = {d["date"]: d["count"] for d in days}
    longest = (0, None, None)
    run, run_start = 0, None
    for d in days:
        if d["count"] > 0:
            run_start = run_start or d["date"]
            run += 1
            if run > longest[0]:
                longest = (run, run_start, d["date"])
        else:
            run, run_start = 0, None
    cur, cur_end = 0, None
    day = today if counts.get(str(today), 0) > 0 else today - dt.timedelta(days=1)
    cur_end = day
    while counts.get(str(day), 0) > 0:
        cur += 1
        day -= dt.timedelta(days=1)
    cur_start = day + dt.timedelta(days=1)
    return {"current": cur, "current_range": (str(cur_start), str(cur_end)) if cur else None,
            "longest": longest[0], "longest_range": (longest[1], longest[2]) if longest[0] else None}


def span(a, b):
    return nice_date(a) if a == b else f"{nice_date(a)} - {nice_date(b)}"


def nice_date(s, year=False):
    d = dt.date.fromisoformat(s)
    return f"{d.strftime('%b')} {d.day}" + (f", {d.year}" if year else "")


# ── shared 3D ball (tech logos) ────────────────────────────────────────────
def ball_defs(card: Card):
    card.defs.append(
        '<radialGradient id="ball" cx="35%" cy="30%" r="75%"><stop offset="0" stop-color="#FFFFFF"/>'
        '<stop offset=".55" stop-color="#EDE6DA"/><stop offset="1" stop-color="#B7AD9E"/></radialGradient>'
        '<radialGradient id="rim" cx="50%" cy="50%" r="50%"><stop offset=".78" stop-color="#000" stop-opacity="0"/>'
        '<stop offset="1" stop-color="#3A332B" stop-opacity=".45"/></radialGradient>'
        '<radialGradient id="shadow" cx="50%" cy="50%" r="50%"><stop offset="0" stop-color="#000" stop-opacity=".55"/>'
        '<stop offset="1" stop-color="#000" stop-opacity="0"/></radialGradient>')


def ball(slug, x, y, r, shadow=True):
    s = []
    if shadow:
        s.append(f'<ellipse cx="{f(x)}" cy="{f(y + r * 1.05)}" rx="{f(r * .9)}" ry="{f(r * .25)}" fill="url(#shadow)"/>')
    s.append(f'<circle cx="{f(x)}" cy="{f(y)}" r="{f(r)}" fill="url(#ball)"/>')
    s.append(f'<circle cx="{f(x)}" cy="{f(y)}" r="{f(r)}" fill="url(#rim)"/>')
    s.append(icon(slug, x, y, r * 1.05, logo_color(slug)))
    s.append(f'<ellipse cx="{f(x - r * .36)}" cy="{f(y - r * .46)}" rx="{f(r * .32)}" ry="{f(r * .17)}" '
             f'fill="#fff" opacity=".85" transform="rotate(-28 {f(x - r * .36)} {f(y - r * .46)})"/>')
    return "".join(s)


# ── 1. header ──────────────────────────────────────────────────────────────
def draw_icon(kind, x, y, col):
    if kind == "pin":
        return (f'<path d="M{f(x)} {f(y + 9)}c-5-6-7-9.5-7-12.5a7 7 0 0 1 14 0c0 3-2 6.5-7 12.5z" fill="none" '
                f'stroke="{col}" stroke-width="1.8"/><circle cx="{f(x)}" cy="{f(y - 3.5)}" r="2.4" fill="{col}"/>')
    if kind == "cap":
        return (f'<path d="M{f(x - 10)} {f(y - 3)}L{f(x)} {f(y - 8)}L{f(x + 10)} {f(y - 3)}L{f(x)} {f(y + 2)}Z" fill="{col}"/>'
                f'<path d="M{f(x - 5.5)} {f(y)}v4.5c3 2.5 8 2.5 11 0V{f(y)}" fill="none" stroke="{col}" stroke-width="1.8"/>'
                f'<path d="M{f(x + 9)} {f(y - 2.5)}v6" stroke="{col}" stroke-width="1.6"/>')
    # book
    return (f'<path d="M{f(x)} {f(y - 5)}c-3-2-6.5-2.5-10-2v13c3.5-.5 7 0 10 2c3-2 6.5-2.5 10-2v-13c-3.5-.5-7 0-10 2z'
            f'M{f(x)} {f(y - 5)}v13" fill="none" stroke="{col}" stroke-width="1.8" stroke-linejoin="round"/>')


def card_header(data, avatar: Image.Image):
    c = Card("header", W, 440, f"{CFG['name']} - GitHub profile header")
    ball_defs(c)
    cx, cy, R = 230, 220, 112
    rnd = random.Random(3)

    # avatar photo (final frame) + mosaic tiles
    buf = io.BytesIO()
    avatar.resize((240, 240)).save(buf, "PNG", optimize=True)
    photo = base64.b64encode(buf.getvalue()).decode()
    c.defs.append(f'<clipPath id="av"><circle cx="{cx}" cy="{cy}" r="{R}"/></clipPath>'
                  '<linearGradient id="ringg" x1="0" y1="0" x2="1" y2="1">'
                  f'<stop offset="0" stop-color="{TANG}"/><stop offset=".5" stop-color="{BUTTER}"/>'
                  f'<stop offset="1" stop-color="{SAGE}"/></linearGradient>'
                  '<linearGradient id="scan" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
                  '<stop offset=".5" stop-color="#fff" stop-opacity=".55"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>')
    c.add(f'<circle cx="{cx}" cy="{cy}" r="{R}" fill="#1C1E22"/>')
    c.add(f'<g clip-path="url(#av)"><image class="ph" href="data:image/png;base64,{photo}" x="{cx - R}" y="{cy - R}" '
          f'width="{2 * R}" height="{2 * R}" preserveAspectRatio="xMidYMid slice"/>')
    if not STATIC:
        s = 9.3
        n = int(2 * R / s)
        small = avatar.resize((n, n), Image.LANCZOS)
        tiles = []
        for j in range(n):
            for i in range(n):
                tx, ty = cx - R + i * s, cy - R + j * s
                if math.hypot(tx + s / 2 - cx, ty + s / 2 - cy) > R - 1:
                    continue
                r, g, b = small.getpixel((i, j))
                ang = math.atan2(ty - cy, tx - cx) + rnd.uniform(-.6, .6)
                dist = rnd.uniform(140, 320)
                d = math.hypot(tx - cx, ty - cy) / R * .6 + rnd.uniform(0, .3)
                tiles.append(f'<rect class="t" x="{f(tx)}" y="{f(ty)}" width="{f(s - .6)}" height="{f(s - .6)}" rx="1.6" '
                             f'fill="#{r:02X}{g:02X}{b:02X}" style="--dx:{f(math.cos(ang) * dist)}px;--dy:{f(math.sin(ang) * dist)}px;'
                             f'--r:{rnd.randint(-200, 200)}deg;animation-delay:{f(d)}s"/>')
        c.add("".join(tiles))
        c.add(f'<rect class="scan" x="{cx - R}" y="{cy - R - 70}" width="{2 * R}" height="60" fill="url(#scan)"/>')
        print(f"  header: {len(tiles)} avatar tiles")
    c.add("</g>")
    c.a(".t{transform-box:fill-box;transform-origin:center;animation:tile 14s cubic-bezier(.2,.8,.2,1) infinite both}"
        "@keyframes tile{0%{transform:translate(var(--dx),var(--dy)) rotate(var(--r)) scale(.2);opacity:0}"
        "16%{transform:none;opacity:1}30%{opacity:1}38%{opacity:0;transform:none}76%{opacity:0;transform:none}"
        "80%{opacity:1;transform:none}86%{opacity:1;transform:none;animation-timing-function:cubic-bezier(.6,0,.9,.4)}"
        "100%{transform:translate(var(--dx),var(--dy)) rotate(var(--r)) scale(.2);opacity:0}}"
        ".ph{animation:ph 14s infinite}@keyframes ph{0%,30%{opacity:0}38%,76%{opacity:1}80%,100%{opacity:0}}"
        ".scan{animation:scan 14s ease-in-out infinite}@keyframes scan{0%,44%{transform:translateY(0)}"
        f"60%,100%{{transform:translateY({2 * R + 140}px)}}}}"
        "@media (prefers-reduced-motion:reduce){.t,.scan{display:none}}")

    # halo of weekly contribution bars
    weeks = [sum(d["count"] for _, d in w) for w in weeks_of(data["days"])][-52:]
    mx = max(weeks) or 1
    bars = []
    for i, v in enumerate(weeks):
        a = math.radians(-90 + i * 360 / len(weeks))
        r0 = R + 26
        ln = 5 + 30 * math.sqrt(v / mx) if v else 4
        col = HEAT[level(v, mx)] if v else "#2A2D33"
        bars.append(f'<line class="hb" x1="{f(cx + math.cos(a) * r0)}" y1="{f(cy + math.sin(a) * r0)}" '
                    f'x2="{f(cx + math.cos(a) * (r0 + ln))}" y2="{f(cy + math.sin(a) * (r0 + ln))}" stroke="{col}" '
                    f'stroke-width="4.2" stroke-linecap="round" style="animation-delay:{f(i * .06)}s"/>')
    c.add("<g>" + "".join(bars) + "</g>")
    c.a(".hb{animation:hb 3.2s ease-in-out infinite}@keyframes hb{0%,100%{opacity:.6}50%{opacity:1}}")

    # spinning gradient ring
    rr = R + 12
    circ = 2 * math.pi * rr
    c.add(f'<g class="ring"><circle cx="{cx}" cy="{cy}" r="{rr}" fill="none" stroke="url(#ringg)" stroke-width="5" '
          f'stroke-linecap="round" stroke-dasharray="{f(circ * .62)} {f(circ * .08)} {f(circ * .2)} {f(circ * .1)}"/></g>')
    c.css.append(f".ring{{transform-origin:{cx}px {cy}px}}")
    c.a(".ring{animation:spin 9s linear infinite}@keyframes spin{to{transform:rotate(360deg)}}")

    # orbiting tech logos
    ro = 192
    c.add(f'<circle cx="{cx}" cy="{cy}" r="{ro}" fill="none" stroke="#34373D" stroke-width="1.4" stroke-dasharray="3 7"/>')
    orb = []
    for i, slug in enumerate(CFG["orbit"][:8]):
        a = math.radians(-90 + i * 45)
        x, y = cx + math.cos(a) * ro, cy + math.sin(a) * ro
        orb.append(f'<g class="ob" style="transform-origin:{f(x)}px {f(y)}px">{ball(slug, x, y, 17, shadow=False)}</g>')
    c.add('<g class="orbit">' + "".join(orb) + "</g>")
    c.css.append(f".orbit{{transform-origin:{cx}px {cy}px}}")
    c.a(".orbit{animation:spin 48s linear infinite}.ob{animation:spin 48s linear infinite reverse}")

    # status bubble
    st = CFG["status"]
    bw = c.tw(st, "m", 13) + 40
    bx, by = cx + 34, cy + 84
    c.add(f'<g class="bub"><rect x="{f(bx)}" y="{f(by)}" width="{f(bw)}" height="30" rx="15" fill="{PANEL}" stroke="{BORDER}"/>'
          f'<circle cx="{f(bx + 16)}" cy="{f(by + 15)}" r="5" fill="{SAGE}"/>'
          f'<circle class="ping" cx="{f(bx + 16)}" cy="{f(by + 15)}" r="5" fill="none" stroke="{SAGE}" stroke-width="2"/>'
          + c.text(bx + 28, by + 20, st, "m", 13, TEXT) + "</g>")
    c.css.append(f".ping{{transform-origin:{f(bx + 16)}px {f(by + 15)}px}}")
    c.a(".ping{animation:ping 2s ease-out infinite}@keyframes ping{0%{transform:scale(1);opacity:.9}100%{transform:scale(2.6);opacity:0}}")

    # right column
    x0 = 470
    p1, p2, p3 = "~/github", " $ ", "whoami"
    c.add(c.text(x0, 86, p1, "m", 18, SAGE) + c.text(x0 + c.tw(p1, "m", 18), 86, p2, "m", 18, TANG)
          + c.text(x0 + c.tw(p1 + p2, "m", 18), 86, p3, "m", 18, MUTED))
    name_size = 70
    while c.tw(CFG["name"], "b8", name_size) > W - x0 - 40:
        name_size -= 2
    c.add(c.text(x0, 164, CFG["name"], "b8", name_size, TEXT, cls="rise"))
    c.a(".rise{animation:rise .9s cubic-bezier(.2,.8,.2,1) both}@keyframes rise{from{opacity:0;transform:translateY(14px)}}")

    # typewriter
    ty, size = 218, 26
    cw = c.tw("M", "m", size)
    c.add(c.text(x0, ty, ">", "m", size, TANG))
    tx = x0 + cw * 2
    roles = CFG["roles"]
    T, slot = 16, 100 / len(roles)
    curk = []
    for i, role in enumerate(roles):
        n = len(role)
        if STATIC and i > 0:
            continue
        p0 = i * slot
        grp = f'<g class="rl{i}">' + c.text(tx, ty, role, "m", size, BUTTER)
        if not STATIC:
            grp += (f'<rect class="ov{i}" x="{f(tx - 2)}" y="{ty - size}" width="{f(n * cw + 4)}" height="{size + 10}" fill="{BG}"/>')
            c.css.append(f".ov{i}{{transform-box:fill-box;transform-origin:100% 50%}}")
            a, b, e1, e2 = p0, p0 + slot * .4, p0 + slot * .8, p0 + slot * .95
            c.a(f".ov{i}{{animation:ov{i} {T}s infinite}}@keyframes ov{i}{{0%{{transform:scaleX(1)}}"
                f"{f(a)}%{{transform:scaleX(1);animation-timing-function:steps({n},end)}}{f(b)}%{{transform:scaleX(0)}}"
                f"{f(e1)}%{{transform:scaleX(0);animation-timing-function:steps({n},end)}}{f(e2)}%,100%{{transform:scaleX(1)}}}}"
                f".rl{i}{{animation:rl{i} {T}s step-end infinite}}@keyframes rl{i}{{0%{{opacity:{1 if i == 0 else 0}}}"
                f"{f(p0)}%{{opacity:1}}{f(p0 + slot)}%{{opacity:0}}100%{{opacity:{1 if i == 0 else 0}}}}}")
            curk.append(f"{f(a)}%{{transform:translateX(0);animation-timing-function:steps({n},end)}}"
                        f"{f(b)}%{{transform:translateX({f(n * cw)}px)}}"
                        f"{f(e1)}%{{transform:translateX({f(n * cw)}px);animation-timing-function:steps({n},end)}}"
                        f"{f(e2)}%{{transform:translateX(0)}}")
        c.add(grp + "</g>")
    cur_x = tx + (len(roles[0]) * cw + 3 if STATIC else 3)
    c.add(f'<g class="cur"><rect class="blink" x="{f(cur_x)}" y="{ty - size + 4}" width="{f(cw * .62)}" height="{size + 2}" fill="{TANG}"/></g>')
    c.a(f".cur{{animation:cur {T}s infinite}}@keyframes cur{{0%{{transform:translateX(0)}}{''.join(curk)}100%{{transform:translateX(0)}}}}"
        ".blink{animation:blink 1s step-end infinite}@keyframes blink{50%{opacity:0}}")

    # info lines
    for k, (kind, txt, col) in enumerate([("pin", CFG["location"], TANG), ("cap", CFG["college"], BUTTER),
                                          ("book", CFG["learning"], SAGE)]):
        y = 266 + k * 32
        c.add(draw_icon(kind, x0 + 10, y - 5, col) + c.text(x0 + 30, y, txt, "m", 16, MUTED))

    # stats row
    stats = [(data["followers"], "followers"), (data["stars"], "stars earned"),
             (data["public_repos"], "public repos"), (data["total_contributions"], "contributions / yr")]
    sx = x0
    for k, (v, lab) in enumerate(stats):
        c.add(f'<g class="pop" style="animation-delay:{f(.3 + k * .12)}s">'
              + c.text(sx, 394, f"{v:,}", "b7", 32, [TANG, BUTTER, SAGE, BLUSH][k])
              + c.text(sx, 414, lab, "m", 12, MUTED) + "</g>")
        sx += max(c.tw(f"{v:,}", "b7", 32), c.tw(lab, "m", 12)) + 46
    c.a(".pop{animation:pop .7s cubic-bezier(.2,1.4,.4,1) both}@keyframes pop{from{opacity:0;transform:translateY(10px)}}")
    chip_label(c, label_for(data) if data["source"] == "sample" else "")
    c.save()


# ── 2. about: chat ─────────────────────────────────────────────────────────
def wrap(card, text, font, size, maxw):
    words, lines, cur = text.split(), [], ""
    for w_ in words:
        t = (cur + " " + w_).strip()
        if card.tw(t, font, size) <= maxw or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w_
    if cur:
        lines.append(cur)
    return lines


def card_about(data, avatar):
    msgs = [m for pair in CFG["chat"] for m in pair]
    size, lh, pad, maxw = 18, 26, 18, 560
    c = Card("about", W, 10, "About me - chat")
    # header bar
    buf = io.BytesIO()
    avatar.resize((72, 72)).save(buf, "PNG")
    c.defs.append('<clipPath id="mini"><circle cx="58" cy="52" r="22"/></clipPath>')
    c.add(f'<rect x="1" y="1" width="{W - 2}" height="102" rx="17" fill="{PANEL}"/><rect x="1" y="80" width="{W - 2}" height="23" fill="{PANEL}"/>'
          f'<line x1="0" y1="103" x2="{W}" y2="103" stroke="{BORDER}"/>'
          f'<image href="data:image/png;base64,{base64.b64encode(buf.getvalue()).decode()}" x="36" y="30" width="44" height="44" clip-path="url(#mini)"/>'
          f'<circle cx="74" cy="68" r="7" fill="{SAGE}" stroke="{PANEL}" stroke-width="3"/>'
          + c.text(96, 48, CFG["name"], "b7", 20, TEXT) + c.text(96, 72, "online · usually replies in a commit", "m", 14, MUTED))
    for k, col in enumerate([TANG, BUTTER, SAGE]):
        c.add(f'<circle cx="{W - 96 + k * 22}" cy="52" r="6" fill="{col}" opacity=".85"/>')
    y = 136
    T = 22.0
    n = len(msgs)
    step = (T - 3.0) / n
    for i, m in enumerate(msgs):
        right = i % 2 == 1
        lines = wrap(c, m, "b5", size, maxw)
        bw = max(c.tw(l, "b5", size) for l in lines) + pad * 2
        bh = len(lines) * lh + 22
        bx = W - 40 - bw if right else 40
        fill, col = (TANG, INK) if right else ("#24272C", TEXT)
        t_type, t_show = i * step, i * step + step * .55
        g = (f'<g class="bb{i}"><rect x="{f(bx)}" y="{y}" width="{f(bw)}" height="{bh}" rx="18" fill="{fill}"/>'
             + "".join(c.text(bx + pad, y + 30 + k * lh, l, "b5", size, col) for k, l in enumerate(lines)) + "</g>")
        c.add(g)
        # typing indicator in the same spot
        if not STATIC:
            tx = W - 40 - 74 if right else 40
            dots = "".join(f'<circle class="dot" cx="{tx + 22 + k * 15}" cy="{y + 22}" r="4.5" fill="{INK if right else MUTED}" '
                           f'style="animation-delay:{f(k * .15)}s"/>' for k in range(3))
            c.add(f'<g class="ty{i}"><rect x="{tx}" y="{y}" width="74" height="44" rx="18" fill="{fill}" opacity=".9"/>{dots}</g>')
            a0, a1, a2 = t_type / T * 100, t_show / T * 100, (T - 1.2) / T * 100
            c.css.append(f".bb{i}{{transform-box:fill-box;transform-origin:{'100%' if right else '0'} 100%}}")
            c.a(f".ty{i}{{animation:ty{i} {T}s infinite}}@keyframes ty{i}{{0%,{f(a0)}%{{opacity:0}}{f(a0 + .1)}%,{f(a1)}%{{opacity:1}}{f(a1 + .1)}%,100%{{opacity:0}}}}"
                f".bb{i}{{animation:bb{i} {T}s infinite}}@keyframes bb{i}{{0%,{f(a1)}%{{opacity:0;transform:scale(.6)}}"
                f"{f(a1 + 1.6)}%{{opacity:1;transform:scale(1.03)}}{f(a1 + 2.6)}%,{f(a2)}%{{opacity:1;transform:scale(1)}}"
                f"{f(a2 + 3)}%,100%{{opacity:0;transform:scale(1)}}}}")
        y += bh + 14
    c.a(".dot{animation:dot 1s ease-in-out infinite}@keyframes dot{0%,60%,100%{transform:translateY(0)}30%{transform:translateY(-6px)}}")
    c.h = y + 22
    c.save()


# ── 3. tech stack: three 3D rings ──────────────────────────────────────────
def card_stack(data):
    c = Card("stack", W, 430, "Tech stack")
    ball_defs(c)
    card_title(c, 40, 56, "Tech Stack", f"{sum(len(r['items']) for r in CFG['stack'])} tools I build with")
    rings = CFG["stack"]
    centers = [(222, 252), (640, 252), (1058, 252)]
    rx, ry, base_r = 178, 72, 27
    dur = 26
    N = 36  # motion samples per revolution
    for ri, (ring, (cx, cy)) in enumerate(zip(rings, centers)):
        tilt = [-9, 7, -9][ri]
        direction = 1 if ri % 2 == 0 else -1
        items = ring["items"]
        c.add(c.text(cx, cy - ry - 58, ring["title"], "m", 13, ring["color"], "middle"))
        c.add(f'<line x1="{cx - 34}" y1="{cy - ry - 48}" x2="{cx + 34}" y2="{cy - ry - 48}" stroke="{ring["color"]}" stroke-width="2" stroke-linecap="round" opacity=".7"/>')
        cid_b, cid_f = c.id("cb"), c.id("cf")
        c.defs.append(f'<clipPath id="{cid_b}"><rect x="{cx - 260}" y="{cy - 260}" width="520" height="260"/></clipPath>'
                      f'<clipPath id="{cid_f}"><rect x="{cx - 260}" y="{cy}" width="520" height="260"/></clipPath>')

        def pos(theta):
            x = cx + rx * math.cos(theta)
            y = cy + ry * math.sin(theta)
            depth = (math.sin(theta) + 1) / 2  # 0 back, 1 front
            return x, y, depth

        def layer(clip, static=False):
            out = []
            for k, slug in enumerate(items):
                ph = 2 * math.pi * k / len(items)
                if static or STATIC:
                    x, y, dp = pos(ph)
                    sc = .62 + .38 * dp
                    out.append(f'<g opacity="{f(.5 + .5 * dp)}" transform="translate({f(x)} {f(y)}) scale({f(sc)})">'
                               f'{ball(slug, 0, 0, base_r)}</g>')
                    continue
                tr, scl, op = [], [], []
                for s_ in range(N + 1):
                    th = ph + direction * 2 * math.pi * s_ / N
                    x, y, dp = pos(th)
                    tr.append(f"{f(x)} {f(y)}")
                    scl.append(f(.62 + .38 * dp))
                    op.append(f(.5 + .5 * dp))
                out.append(f'<g><animateTransform attributeName="transform" type="translate" values="{";".join(tr)}" dur="{dur}s" repeatCount="indefinite"/>'
                           f'<g><animateTransform attributeName="transform" type="scale" values="{";".join(scl)}" dur="{dur}s" repeatCount="indefinite"/>'
                           f'<animate attributeName="opacity" values="{";".join(op)}" dur="{dur}s" repeatCount="indefinite"/>'
                           f'{ball(slug, 0, 0, base_r)}</g></g>')
            return f'<g clip-path="url(#{clip})">' + "".join(out) + "</g>"

        ring_back = (f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" fill="none" stroke="{ring["color"]}" stroke-opacity=".22" stroke-width="10"/>'
                     f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" fill="none" stroke="{ring["color"]}" stroke-opacity=".55" stroke-width="1.5" stroke-dasharray="2 6"/>')
        floor = f'<ellipse cx="{cx}" cy="{cy + ry + 46}" rx="{rx * .8}" ry="16" fill="url(#shadow)" opacity=".5"/>'
        anim = layer(cid_b) + ring_back + layer(cid_f)
        g = f'<g transform="rotate({tilt} {cx} {cy})">'
        if STATIC:
            c.add(floor + g + anim + "</g>")
        else:
            stat = layer(cid_b, True) + ring_back + layer(cid_f, True)
            c.add(floor + f'<g class="smil">{g}{anim}</g></g><g class="rm">{g}{stat}</g></g>')
    c.save()


# ── 4a. stats: isometric bars + rank coin ──────────────────────────────────
def rank_of(data):
    score = (data["commits"] + data["prs"] * 3 + data["issues"] + data["stars"] * 4
             + data["followers"] * 2 + data["total_contributions"] * .5 + data["contributed_to"] * 5)
    for r, t in (("S", 1000), ("A+", 500), ("A", 250), ("A-", 120), ("B+", 50)):
        if score >= t:
            return r, score
    return "B", score


def iso_bar(x, y, w, h, d, col):
    """Isometric box standing on (x, y) floor point; returns polygons."""
    top = mix(col, "#FFFFFF", .25)
    side = mix(col, "#000000", .35)
    return (f'<polygon points="{f(x)},{f(y)} {f(x + w)},{f(y)} {f(x + w)},{f(y - h)} {f(x)},{f(y - h)}" fill="{col}"/>'
            f'<polygon points="{f(x + w)},{f(y)} {f(x + w + d)},{f(y - d * .6)} {f(x + w + d)},{f(y - h - d * .6)} {f(x + w)},{f(y - h)}" fill="{side}"/>'
            f'<polygon points="{f(x)},{f(y - h)} {f(x + w)},{f(y - h)} {f(x + w + d)},{f(y - h - d * .6)} {f(x + d)},{f(y - h - d * .6)}" fill="{top}"/>')


def card_stats(data):
    c = Card("stats", HALF, 400, "GitHub stats")
    card_title(c, 32, 50, "GitHub Stats")
    chip_label(c, label_for(data))
    items = [("Commits", data["commits"], TANG), ("PRs", data["prs"], BUTTER), ("Issues", data["issues"], SAGE),
             ("Stars", data["stars"], BLUSH), ("Contributed", data["contributed_to"], mix(TANG, BUTTER, .5))]
    ref = math.log10(max(max(v for _, v, _ in items), 50) + 1)
    floor_y, maxh, bw, gap, x = 330, 200, 34, 30, 44
    # floor grid
    c.add(f'<polygon points="30,{floor_y + 6} 380,{floor_y + 6} 400,{floor_y - 6} 50,{floor_y - 6}" fill="#17191C" stroke="{BORDER}"/>')
    for i, (lab, v, col) in enumerate(items):
        h = max(6, maxh * math.log10(v + 1) / ref)
        d = .15 + i * .12
        c.add(f'<g class="grow" style="animation-delay:{f(d)}s">{iso_bar(x, floor_y, bw, h, 14, col)}</g>')
        c.add(f'<g class="val" style="animation-delay:{f(d + .7)}s">'
              + c.text(x + bw / 2 + 7, floor_y - h - 18, f"{v:,}", "b7", 18, TEXT, "middle") + "</g>")
        c.add(c.text(x + bw / 2 + 4, floor_y + 30, lab, "m", 12, MUTED, "middle"))
        x += bw + gap + 14
    c.css.append(f".grow{{transform-origin:0 {floor_y}px}}")
    c.a(".grow{animation:grow 1.1s cubic-bezier(.2,.9,.3,1.15) both}@keyframes grow{from{transform:scaleY(0)}}"
        ".val{animation:val .5s cubic-bezier(.2,1.6,.4,1) both}@keyframes val{from{opacity:0;transform:translateY(8px)}}")
    # rank coin
    rank, _ = rank_of(data)
    cx, cy = 512, 205
    c.defs.append('<linearGradient id="gold" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#FFE9A3"/>'
                  '<stop offset=".45" stop-color="#FFD45C"/><stop offset="1" stop-color="#C98A1E"/></linearGradient>'
                  '<linearGradient id="goldEdge" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#8A5A12"/>'
                  '<stop offset=".5" stop-color="#E3A83A"/><stop offset="1" stop-color="#8A5A12"/></linearGradient>')
    coin = (f'<ellipse cx="{cx}" cy="{cy + 8}" rx="66" ry="66" fill="url(#goldEdge)"/>'
            f'<circle cx="{cx}" cy="{cy}" r="66" fill="url(#gold)"/>'
            f'<circle cx="{cx}" cy="{cy}" r="54" fill="none" stroke="#B9791A" stroke-width="2.5" stroke-dasharray="1 5" stroke-linecap="round"/>'
            + c.text(cx, cy + 20, rank, "b8", 56 if len(rank) == 1 else 46, "#5A3A08", "middle")
            + f'<path d="M{cx - 40} {cy - 40}a58 58 0 0 1 40-17" stroke="#fff" stroke-width="5" stroke-linecap="round" fill="none" opacity=".6"/>')
    c.add(f'<ellipse cx="{cx}" cy="{cy + 92}" rx="54" ry="9" fill="url(#shadow)"/>')
    c.add(f'<g class="coin">{coin}</g>')
    c.add(c.text(cx, cy + 128, "rank", "m", 13, MUTED, "middle"))
    c.css.append(f".coin{{transform-origin:{cx}px {cy}px}}")
    c.a(".coin{animation:flip 6s ease-in-out infinite}@keyframes flip{0%,70%{transform:scaleX(1)}80%{transform:scaleX(.04)}"
        "90%{transform:scaleX(-1)}92%{transform:scaleX(-1)}100%{transform:scaleX(1)}}")
    c.save()


# ── 4b. languages: tilted 3D donut ─────────────────────────────────────────
def card_langs(data):
    c = Card("languages", HALF, 400, "Most used languages")
    card_title(c, 32, 50, "Most Used Languages")
    langs = sorted(data["languages"].items(), key=lambda kv: -kv[1])
    total = sum(v for _, v in langs) or 1
    top = langs[:5]
    rest = sum(v for _, v in langs[5:])
    if rest:
        top.append(("Other", rest))
    cols = [TANG, BUTTER, SAGE, BLUSH, "#E8C9A0", "#6E6A64"]
    cx, cy, rx, ry, irx, iry, dep = 195, 215, 140, 82, 70, 41, 26

    def P(a, r1, r2, dy=0):
        return cx + r1 * math.cos(a), cy + r2 * math.sin(a) + dy

    def arc(a1, a2, r1, r2, dy=0, rev=False):
        large = 1 if abs(a2 - a1) > math.pi else 0
        x, y = P(a2 if not rev else a1, r1, r2, dy)
        return f"A{f(r1)} {f(r2)} 0 {large} {0 if rev else 1} {f(x)} {f(y)}"

    a = -math.pi / 2
    walls, tops = [], []
    for i, (name, v) in enumerate(top):
        a2 = a + 2 * math.pi * v / total
        col = cols[i % len(cols)]
        dark = mix(col, "#000000", .38)
        x1, y1 = P(a, rx, ry)
        ix2, iy2 = P(a2, irx, iry)
        tops.append((i, f'<path d="M{f(x1)} {f(y1)}{arc(a, a2, rx, ry)}L{f(ix2)} {f(iy2)}{arc(a, a2, irx, iry, rev=True)}Z" fill="{col}" stroke="{BG}" stroke-width="1.5"/>'))
        # outer front wall: portion of the slice with sin > 0
        lo, hi = max(a, 0), min(a2, math.pi)
        for off in (0, 2 * math.pi):
            l2, h2 = max(a, off), min(a2, off + math.pi)
            if h2 > l2:
                p1 = P(l2, rx, ry)
                p2 = P(h2, rx, ry, dep)
                walls.append((i, f'<path d="M{f(p1[0])} {f(p1[1])}{arc(l2, h2, rx, ry)}L{f(p2[0])} {f(p2[1])}'
                                 f'{arc(l2, h2, rx, ry, dep, rev=True)}Z" fill="{dark}"/>'))
        a = a2
    # inner back wall (visible through the hole)
    ib = (f'<path d="M{f(cx - irx)} {f(cy)}A{irx} {iry} 0 0 1 {f(cx + irx)} {f(cy)}L{f(cx + irx)} {f(cy + dep)}'
          f'A{irx} {iry} 0 0 0 {f(cx - irx)} {f(cy + dep)}Z" fill="#0B0C0E"/>')
    c.add(f'<ellipse cx="{cx}" cy="{cy + dep + 20}" rx="{rx}" ry="{ry * .5}" fill="url(#shd)"/>')
    c.defs.append('<radialGradient id="shd"><stop offset="0" stop-color="#000" stop-opacity=".6"/><stop offset="1" stop-color="#000" stop-opacity="0"/></radialGradient>')
    groups: dict = {}
    for i, s in walls:
        groups.setdefault(i, ["", ""])[0] += s
    for i, s in tops:
        groups.setdefault(i, ["", ""])[1] += s
    body = ib
    for i in sorted(groups):
        cls = "slice lift" if i == 0 else "slice"
        body += f'<g class="{cls}" style="animation-delay:{f(.15 + i * .16)}s"><g>{groups[i][0]}{groups[i][1]}</g></g>'
    c.add(body)
    c.a(".slice{animation:drop .8s cubic-bezier(.2,.9,.3,1.2) both}@keyframes drop{from{opacity:0;transform:translateY(-40px)}}"
        ".lift>g{animation:lift 4s ease-in-out 1.6s infinite}@keyframes lift{0%,100%{transform:translateY(0)}50%{transform:translateY(-10px)}}")
    # legend
    lx, ly = 372, 128
    for i, (name, v) in enumerate(top):
        pct = 100 * v / total
        y = ly + i * 38
        c.add(f'<rect x="{lx}" y="{y - 12}" width="14" height="14" rx="4" fill="{cols[i % len(cols)]}"/>'
              + c.text(lx + 24, y, name, "b5", 16, TEXT) + c.text(HALF - 34, y, f"{pct:.1f}%", "m", 14, MUTED, "end"))
    c.save()


# ── 5. streak ──────────────────────────────────────────────────────────────
def card_streak(data):
    c = Card("streak", W, 250, "Contribution streak")
    s = streaks(data["days"])
    first, last = data["days"][0]["date"], data["days"][-1]["date"]
    cols = [(213, "Total Contributions", f"{data['total_contributions']:,}", f"{nice_date(first, True)} - Present", TANG),
            (640, "Current Streak", str(s["current"]),
             span(*s["current_range"]) if s["current_range"] else "start one today", BUTTER),
            (1067, "Longest Streak", str(s["longest"]),
             span(*s["longest_range"]) if s["longest_range"] else "-", SAGE)]
    for x in (426, 853):
        c.add(f'<line x1="{x}" y1="40" x2="{x}" y2="210" stroke="{BORDER}" stroke-width="1.5"/>')
    for i, (x, lab, val, rng, col) in enumerate(cols):
        if i == 1:
            r = 58
            circ = 2 * math.pi * r
            frac = min(1, s["current"] / max(s["longest"], 1))
            c.add(f'<circle cx="{x}" cy="108" r="{r}" fill="none" stroke="#24272C" stroke-width="8"/>'
                  f'<circle class="prog" cx="{x}" cy="108" r="{r}" fill="none" stroke="{BUTTER}" stroke-width="8" stroke-linecap="round" '
                  f'stroke-dasharray="{f(circ * frac)} {f(circ)}" transform="rotate(-90 {x} 108)"/>')
            c.a(f".prog{{animation:prog 1.6s cubic-bezier(.3,.8,.3,1) both}}@keyframes prog{{from{{stroke-dasharray:0 {f(circ)}}}}}")
            # flame
            fx, fy = x, 46
            c.add(f'<g class="flame"><circle cx="{fx}" cy="{fy + 4}" r="17" fill="{BG}"/>'
                  f'<path d="M{fx} {fy - 13}c7 8 11 13 11 19a11 11 0 0 1-22 0c0-4 2-7 5-10c0 4 2 6 4 6c0-5-1-10 2-15z" fill="{TANG}"/>'
                  f'<path class="core" d="M{fx} {fy - 1}c4 4 6 7 6 10a6 6 0 0 1-12 0c0-3 2-6 6-10z" fill="{BUTTER}"/></g>')
            c.css.append(f".flame{{transform-origin:{fx}px {fy + 12}px}}.core{{transform-box:fill-box;transform-origin:50% 100%}}")
            c.a(".flame{animation:flick 1.4s ease-in-out infinite}@keyframes flick{0%,100%{transform:scale(1) skewX(0)}"
                "33%{transform:scale(1.06,.95) skewX(-3deg)}66%{transform:scale(.97,1.05) skewX(3deg)}}"
                ".core{animation:core .9s ease-in-out infinite}@keyframes core{50%{transform:scaleY(.8)}}")
            c.add(c.text(x, 124, val, "b8", 46, TEXT, "middle"))
            c.add(c.text(x, 200, lab, "b7", 18, col, "middle"))
            c.add(c.text(x, 224, rng, "m", 13, MUTED, "middle"))
        else:
            c.add(f'<g class="pop2" style="animation-delay:{f(.2 + i * .2)}s">' + c.text(x, 126, val, "b8", 52, TEXT, "middle") + "</g>")
            c.add(c.text(x, 172, lab, "b7", 18, col, "middle"))
            c.add(c.text(x, 198, rng, "m", 13, MUTED, "middle"))
    c.a(".pop2{animation:pop2 .8s cubic-bezier(.2,1.4,.4,1) both}@keyframes pop2{from{opacity:0;transform:translateY(12px)}}")
    c.save()


# ── 6. contribution tetris ─────────────────────────────────────────────────
def card_tetris(data):
    cols = weeks_of(data["days"])[-53:]
    mx = max(d["count"] for d in data["days"]) or 1
    cell, gap = 17, 4
    step = cell + gap
    gx, gy = 100, 120
    c = Card("tetris", W, 360, "Contribution Tetris")
    card_title(c, 40, 50, "Contribution Tetris", f"{data['total_contributions']:,} contributions in the last year")
    chip_label(c, label_for(data))
    T, colstep = 16, .1
    # weekday labels
    for r, lab in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        c.add(c.text(gx - 14, gy + r * step + 13, lab, "m", 12, MUTED, "end"))
    # month labels (under the grid)
    last_m = None
    for ci, col in enumerate(cols):
        dte = dt.date.fromisoformat(col[0][1]["date"])
        if dte.month != last_m and (col[0][0] == 0 or ci == 0) and dte.day <= 7 or ci == 0:
            if ci < len(cols) - 2:
                c.add(c.text(gx + ci * step, gy + 7 * step + 18, dte.strftime("%b"), "m", 12, MUTED))
            last_m = dte.month
    # crane rail + gantry
    rail_y = 82
    gw = len(cols) * step
    c.add(f'<line x1="{gx - 10}" y1="{rail_y}" x2="{gx + gw + 4}" y2="{rail_y}" stroke="#3A3D43" stroke-width="4" stroke-linecap="round"/>'
          + "".join(f'<line x1="{gx + i * 60}" y1="{rail_y - 4}" x2="{gx + i * 60 + 8}" y2="{rail_y + 4}" stroke="#2A2D33" stroke-width="2"/>'
                    for i in range(int(gw / 60) + 1)))
    mask, cells = [], []
    busiest = max(data["days"], key=lambda d: d["count"])
    today = data["days"][-1]["date"]
    for ci, col in enumerate(cols):
        for (wd, d) in col:
            x, y = gx + ci * step, gy + wd * step
            lv = level(d["count"], mx)
            delay = ci * colstep + (6 - wd) * .015
            mask.append(f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="4" fill="#fff"/>')
            rect = f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="4" fill="{HEAT[lv]}"/>'
            if d["date"] == today:
                rect += f'<rect class="today" x="{x - 2}" y="{y - 2}" width="{cell + 4}" height="{cell + 4}" rx="5" fill="none" stroke="{TEXT}" stroke-width="1.6"/>'
            cells.append(f'<g class="clr"><g class="drp" style="--h:{-(y - rail_y + 10)}px;animation-delay:{f(delay)}s">{rect}</g></g>')
    c.defs.append(f'<mask id="cm">{"".join(mask)}</mask>'
                  '<linearGradient id="sw" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
                  '<stop offset=".5" stop-color="#fff" stop-opacity=".35"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>')
    c.add("".join(cells))
    drop_end = (len(cols) * colstep + .6) / T * 100
    c.css.append(".clr{transform-box:fill-box;transform-origin:center}.today{transform-box:fill-box;transform-origin:center}")
    c.a(f".drp{{animation:drp {T}s infinite both}}@keyframes drp{{0%{{transform:translateY(var(--h));opacity:0;animation-timing-function:cubic-bezier(.5,0,1,.6)}}"
        f"1%{{opacity:1}}3.4%{{transform:translateY(0);animation-timing-function:ease-out}}4.2%{{transform:translateY(-6px);animation-timing-function:ease-in}}"
        f"5%{{transform:translateY(0)}}84%{{transform:translateY(0);opacity:1}}84.1%,100%{{transform:translateY(var(--h));opacity:0}}}}"
        ".clr{animation:clr 16s infinite}@keyframes clr{0%,74%{transform:scale(1);opacity:1}78%{transform:scale(1.5);opacity:.9}"
        "83%{transform:scale(0);opacity:0}99.9%{transform:scale(0);opacity:0}100%{transform:scale(1);opacity:1}}"
        ".today{animation:tp 1.6s ease-in-out infinite}@keyframes tp{50%{transform:scale(1.25);opacity:.3}}")
    # light sweep through the cells
    c.add(f'<g mask="url(#cm)"><rect class="sweep" x="{gx - 200}" y="{gy}" width="160" height="{7 * step}" fill="url(#sw)"/></g>')
    c.a(f".sweep{{animation:sweep 16s ease-in-out infinite}}@keyframes sweep{{0%,{f(drop_end + 2)}%{{transform:translateX(0)}}"
        f"{f(drop_end + 20)}%,100%{{transform:translateX({gw + 260}px)}}}}")
    # gantry crane: trolley, cable, claw with a block, riding over the dropping column
    trolley = (f'<rect x="{gx - 12}" y="{rail_y - 11}" width="{cell + 24}" height="14" rx="3" fill="{BUTTER}"/>'
               f'<circle cx="{gx - 4}" cy="{rail_y + 3}" r="3" fill="#1C1E22"/><circle cx="{gx + cell + 4}" cy="{rail_y + 3}" r="3" fill="#1C1E22"/>'
               f'<line x1="{gx + cell / 2}" y1="{rail_y + 3}" x2="{gx + cell / 2}" y2="{rail_y + 18}" stroke="#C9C2B8" stroke-width="1.6"/>'
               f'<path d="M{gx - 1} {rail_y + 30}v-10h{cell + 2}v10" fill="none" stroke="#C9C2B8" stroke-width="2.2" stroke-linejoin="round"/>'
               f'<rect class="held" x="{gx + 1}" y="{rail_y + 21}" width="{cell - 2}" height="{cell - 4}" rx="3" fill="{TANG}"/>')
    c.add(f'<g class="crane">{trolley}</g>')
    ce = len(cols) * colstep / T * 100
    c.a(f".crane{{animation:crane {T}s infinite}}@keyframes crane{{0%{{transform:translateX(0);animation-timing-function:steps({len(cols)},end)}}"
        f"{f(ce)}%{{transform:translateX({(len(cols)) * step}px)}}{f(ce + 3)}%{{transform:translateX({(len(cols) - 1) * step}px)}}"
        f"80%{{transform:translateX({(len(cols) - 1) * step}px)}}95%,100%{{transform:translateX(0)}}}}"
        f".held{{animation:held {colstep}s step-end infinite}}@keyframes held{{60%{{opacity:0}}}}")
    if STATIC:
        c.body[-1] = f'<g transform="translate({(len(cols) - 1) * step} 0)">{trolley}</g>'
    # busiest-day tooltip
    for ci, col in enumerate(cols):
        for wd, d in col:
            if d["date"] == busiest["date"] and busiest["count"]:
                x, y = gx + ci * step + cell / 2, gy + wd * step
                label = f"{busiest['count']} contributions · {nice_date(d['date'])}"
                tw_ = c.tw(label, "m", 12) + 20
                tx = min(max(x - tw_ / 2, 20), W - tw_ - 20)
                c.add(f'<g class="tip"><rect x="{f(tx)}" y="{f(y - 40)}" width="{f(tw_)}" height="26" rx="8" fill="{TEXT}"/>'
                      f'<path d="M{f(x - 6)} {f(y - 14)}l6 7l6-7z" fill="{TEXT}"/>'
                      + c.text(tx + tw_ / 2, y - 22, label, "m", 12, INK, "middle") + "</g>")
                c.a(f".tip{{animation:tip {T}s infinite}}@keyframes tip{{0%,{f(drop_end + 2)}%{{opacity:0;transform:translateY(6px)}}"
                    f"{f(drop_end + 5)}%,72%{{opacity:1;transform:translateY(0)}}75%,100%{{opacity:0}}}}")
    # legend
    lx = W - 40 - 6 * 21 - c.tw("Less", "m", 12) - c.tw("More", "m", 12) - 20
    c.add(c.text(lx, gy + 7 * step + 46, "Less", "m", 12, MUTED))
    lx += c.tw("Less", "m", 12) + 8
    for i, col in enumerate(HEAT):
        c.add(f'<rect x="{f(lx + i * 21)}" y="{gy + 7 * step + 34}" width="16" height="16" rx="4" fill="{col}"/>')
    c.add(c.text(lx + 6 * 21 + 4, gy + 7 * step + 46, "More", "m", 12, MUTED))
    c.save()


# ── 7. 60-day activity ribbon ──────────────────────────────────────────────
def card_activity(data):
    days = data["days"][-60:]
    c = Card("activity", W, 380, "Contribution activity, last 60 days")
    card_title(c, 40, 50, "Contribution Activity", "last 60 days")
    chip_label(c, label_for(data))
    mx = max(d["count"] for d in days) or 1
    x0, floor_y, span_w, maxh, dx, dy = 70, 320, 1110, 190, 26, -18
    step = span_w / (len(days) - 1)
    # isometric floor grid
    g = []
    for i in range(0, 61, 5):
        x = x0 + i * step
        g.append(f'<line x1="{f(x)}" y1="{floor_y}" x2="{f(x + dx * 2)}" y2="{floor_y + dy * 2}" stroke="#202328"/>')
    for k in range(3):
        g.append(f'<line x1="{x0}" y1="{f(floor_y + dy * k)}" x2="{f(x0 + span_w + 0)}" y2="{f(floor_y + dy * k)}" stroke="#202328"/>')
    for h in (.25, .5, .75, 1):
        y = floor_y - maxh * h
        g.append(f'<line x1="{x0}" y1="{f(y)}" x2="{x0 + span_w}" y2="{f(y)}" stroke="#1A1C20" stroke-dasharray="2 6"/>')
        c.add(c.text(x0 - 12, y + 4, f"{round(mx * h)}", "m", 11, "#5E5A55", "end"))
    c.add("".join(g))
    pts = [(x0 + i * step, floor_y - max(3, maxh * d["count"] / mx)) for i, d in enumerate(days)]
    roofs = []
    for i in range(len(pts) - 1):
        (xa, ya), (xb, yb) = pts[i], pts[i + 1]
        hgt = (2 * floor_y - ya - yb) / 2 / maxh
        col = mix(BUTTER, TANG, min(1, hgt * 1.2))
        if hgt < .03:
            col = "#3A3328"
        roofs.append(f'<polygon points="{f(xa)},{f(ya)} {f(xb)},{f(yb)} {f(xb + dx)},{f(yb + dy)} {f(xa + dx)},{f(ya + dy)}" fill="{col}" stroke="{col}" stroke-width=".6"/>')
    front = (f'M{f(pts[0][0])} {floor_y}' + "".join(f'L{f(x)} {f(y)}' for x, y in pts) + f'L{f(pts[-1][0])} {floor_y}Z')
    endcap = (f'<polygon points="{f(pts[-1][0])},{floor_y} {f(pts[-1][0])},{f(pts[-1][1])} {f(pts[-1][0] + dx)},{f(pts[-1][1] + dy)} '
              f'{f(pts[-1][0] + dx)},{floor_y + dy}" fill="#7A4A22"/>')
    c.defs.append(f'<linearGradient id="ff" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{TANG}" stop-opacity=".95"/>'
                  f'<stop offset="1" stop-color="{TANG}" stop-opacity=".08"/></linearGradient>')
    c.add(f'<g class="rib">{"".join(roofs)}{endcap}<path d="{front}" fill="url(#ff)"/>'
          f'<path d="M{" L".join(f"{f(x)} {f(y)}" for x, y in pts)}" fill="none" stroke="{BUTTER}" stroke-width="2"/></g>')
    c.css.append(f".rib{{transform-origin:0 {floor_y}px}}")
    c.a(".rib{animation:rib 1.6s cubic-bezier(.2,.9,.3,1.1) both}@keyframes rib{from{transform:scaleY(0)}}")
    # dot riding the ridge (SMIL animateMotion)
    ridge = "M" + " L".join(f"{f(x)} {f(y - 2)}" for x, y in pts)
    if not STATIC:
        c.add(f'<g class="smil"><circle r="6" fill="{TEXT}" stroke="{TANG}" stroke-width="3">'
              f'<animateMotion dur="9s" repeatCount="indefinite" path="{ridge}" begin="1.6s"/>'
              f'<animate attributeName="opacity" values="0;1;1;0" keyTimes="0;.05;.95;1" dur="9s" begin="1.6s" repeatCount="indefinite"/></circle></g>')
    # peak tag
    pk = max(range(len(days)), key=lambda i: days[i]["count"])
    if days[pk]["count"]:
        px, py = pts[pk]
        lab = f"peak · {days[pk]['count']} on {nice_date(days[pk]['date'])}"
        tw_ = c.tw(lab, "m", 12) + 22
        tx = min(px - tw_ / 2, W - tw_ - 30)
        c.add(f'<g class="peak"><line x1="{f(px)}" y1="{f(py - 6)}" x2="{f(px)}" y2="{f(py - 30)}" stroke="{TEXT}" stroke-width="1.4"/>'
              f'<rect x="{f(tx)}" y="{f(py - 58)}" width="{f(tw_)}" height="26" rx="8" fill="{TEXT}"/>'
              + c.text(tx + tw_ / 2, py - 40, lab, "m", 12, INK, "middle") + "</g>")
        c.a(".peak{animation:pk .6s 1.5s cubic-bezier(.2,1.5,.4,1) both}@keyframes pk{from{opacity:0;transform:translateY(8px)}}")
    # date labels
    for i in (0, 15, 30, 45, 59):
        c.add(c.text(x0 + i * step, floor_y + 28, nice_date(days[i]["date"]), "m", 12, MUTED, "middle"))
    c.save()


# ── 8. trophy cabinet ──────────────────────────────────────────────────────
METALS = {"gold": ("#FFE7A0", "#FFD45C", "#B07A16"), "silver": ("#FFFFFF", "#D9D6D1", "#8E8A84"),
          "bronze": ("#FFD0A8", "#D98A4E", "#7A4620"), "steel": ("#8C8F95", "#5E6168", "#33363B")}


def card_trophies(data):
    years = (dt.date.fromisoformat(data["days"][-1]["date"]) - dt.date.fromisoformat(data["created_at"][:10])).days / 365.25
    rows = [("Commits", data["commits"], (10, 100, 500)), ("Stars", data["stars"], (5, 50, 200)),
            ("Pull Requests", data["prs"], (3, 20, 100)), ("Repositories", data["public_repos"], (5, 15, 30)),
            ("Followers", data["followers"], (5, 25, 100)), ("Issues", data["issues"], (3, 20, 100)),
            ("Years on GitHub", round(years, 1), (1, 3, 5))]
    c = Card("trophies", W, 400, "Trophy cabinet")
    card_title(c, 40, 50, "Trophy Cabinet", "auto-ranked from my GitHub activity")
    chip_label(c, label_for(data))
    for m, (hi, mid, lo) in METALS.items():
        c.defs.append(f'<linearGradient id="cy{m}" x1="0" y1="0" x2="1" y2="0" spreadMethod="repeat">'
                      f'<stop offset="0" stop-color="{lo}"/><stop offset=".3" stop-color="{mid}"/><stop offset=".45" stop-color="{hi}"/>'
                      f'<stop offset=".62" stop-color="{mid}"/><stop offset="1" stop-color="{lo}"/></linearGradient>')
    c.defs.append('<linearGradient id="spot" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFF4DC" stop-opacity=".22"/>'
                  '<stop offset="1" stop-color="#FFF4DC" stop-opacity="0"/></linearGradient>')
    slot = (W - 80) / 7
    cup = ("M-26 -62h52v6c0 26-10 40-26 44c-16-4-26-18-26-44z"          # bowl
           "M-26 -54c-14 0-18 6-18 12c0 9 8 15 20 16v-6c-8-1-13-4-13-10c0-4 3-6 11-6z"  # left handle
           "M26 -54c14 0 18 6 18 12c0 9-8 15-20 16v-6c8-1 13-4 13-10c0-4-3-6-11-6z"     # right handle
           "M-5 -12h10v14h-10z M-18 2h36l4 10h-44z")                      # stem + foot
    for i, (lab, v, (b, s_, g_)) in enumerate(rows):
        cx = 40 + slot * i + slot / 2
        metal, rank, nxt = ("gold", "S", None) if v >= g_ else ("silver", "A", g_) if v >= s_ else \
            ("bronze", "B", s_) if v >= b else ("steel", "C", b)
        prog = 1 if nxt is None else min(1, v / nxt)
        top = 128
        # spotlight
        c.add(f'<polygon points="{f(cx - 14)},70 {f(cx + 14)},70 {f(cx + 58)},300 {f(cx - 58)},300" fill="url(#spot)"/>')
        # pedestal
        c.add(f'<rect x="{f(cx - 46)}" y="262" width="92" height="34" fill="#1E2024"/>'
              f'<ellipse cx="{f(cx)}" cy="296" rx="46" ry="10" fill="#1E2024"/>'
              f'<ellipse cx="{f(cx)}" cy="262" rx="46" ry="10" fill="#2E3137" stroke="#3A3D43"/>')
        c.add(f'<ellipse class="tsh" cx="{f(cx)}" cy="262" rx="30" ry="6" fill="#000" opacity=".5" style="animation-delay:{f(i * .3)}s"/>')
        clip = c.id("tc")
        c.defs.append(f'<clipPath id="{clip}"><path transform="translate({f(cx)} {top + 108})" d="{cup}"/></clipPath>')
        trophy = (f'<g clip-path="url(#{clip})"><rect class="turn" x="{f(cx - 140)}" y="{top + 30}" width="280" height="100" fill="url(#cy{metal})"/></g>'
                  + c.text(cx, top + 82, rank, "b8", 24, METALS[metal][2], "middle", extra=' opacity=".9"'))
        c.add(f'<g class="float" style="animation-delay:{f(i * .3)}s">{trophy}</g>')
        c.add(c.text(cx, 326, lab, "b7", 15, TEXT, "middle"))
        val = f"{v:g}" if isinstance(v, float) else f"{v:,}"
        sub = f"{val} / {nxt:,}" if nxt else f"{val} · max"
        c.add(c.text(cx, 346, sub, "m", 12, MUTED, "middle"))
        c.add(f'<rect x="{f(cx - 50)}" y="358" width="100" height="6" rx="3" fill="#24272C"/>'
              f'<rect class="bar" x="{f(cx - 50)}" y="358" width="{f(max(4, 100 * prog))}" height="6" rx="3" fill="{METALS[metal][1]}" style="animation-delay:{f(.3 + i * .1)}s"/>')
    c.css.append(".bar{transform-box:fill-box;transform-origin:0 50%}.tsh{transform-box:fill-box;transform-origin:center}")
    c.a(".turn{animation:turn 5s linear infinite}@keyframes turn{to{transform:translateX(140px)}}"
        ".float{animation:float 3.6s ease-in-out infinite}@keyframes float{0%,100%{transform:translateY(0)}50%{transform:translateY(-9px)}}"
        ".tsh{animation:tsh 3.6s ease-in-out infinite}@keyframes tsh{50%{transform:scale(.8);opacity:.3}}"
        ".bar{animation:bar 1.2s cubic-bezier(.3,.8,.3,1) both}@keyframes bar{from{transform:scaleX(0)}}")
    c.save()


# ── 9. achievements ────────────────────────────────────────────────────────
KNOWN_ACH = ["Pull Shark", "YOLO", "Quickdraw", "Starstruck", "Pair Extraordinaire", "Galaxy Brain", "Public Sponsor"]


def ach_glyph(name, cx, cy, col):
    k = name.lower()
    s = f'fill="none" stroke="{col}" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"'
    if "shark" in k:
        return (f'<path d="M{cx - 22} {cy + 10}q6-5 11 0t11 0t11 0t11 0" {s}/>'
                f'<path d="M{cx - 8} {cy + 4}q4-22 20-24q-6 10-4 24z" fill="{col}"/>'
                f'<circle cx="{cx - 12}" cy="{cy - 14}" r="3" fill="{col}"/><circle cx="{cx - 12}" cy="{cy - 2}" r="3" fill="{col}"/>'
                f'<path d="M{cx - 12} {cy - 11}v6" {s}/>')
    if "yolo" in k:
        return (f'<path d="M{cx - 14} {cy + 14}l26-26M{cx + 2} {cy - 13}h11v11" {s}/>'
                f'<path d="M{cx - 18} {cy - 4}l6 2l-2 6" {s}/><circle cx="{cx - 16}" cy="{cy + 16}" r="3" fill="{col}"/>')
    if "quick" in k:
        return f'<path d="M{cx + 4} {cy - 20}l-14 22h10l-4 18l14-24h-10z" fill="{col}"/>'
    if "star" in k:
        pts = " ".join(f"{f(cx + (18 if j % 2 == 0 else 8) * math.cos(math.radians(-90 + j * 36)))},"
                       f"{f(cy + (18 if j % 2 == 0 else 8) * math.sin(math.radians(-90 + j * 36)))}" for j in range(10))
        return f'<polygon points="{pts}" fill="{col}"/>'
    if "pair" in k:
        return f'<circle cx="{cx - 7}" cy="{cy}" r="11" {s}/><circle cx="{cx + 7}" cy="{cy}" r="11" {s}/>'
    if "galaxy" in k:
        return f'<path d="M{cx} {cy}m-2 0a3 3 0 1 1 5 2a8 8 0 1 1-12-6a13 13 0 1 1 20 10" {s}/>'
    return f'<path d="M{cx} {cy + 14}c-16-10-20-18-14-25c4-5 11-3 14 2c3-5 10-7 14-2c6 7 2 15-14 25z" fill="{col}"/>'


def hexagon(cx, cy, r):
    return " ".join(f"{f(cx + r * math.cos(math.radians(30 + 60 * k)))},{f(cy + r * math.sin(math.radians(30 + 60 * k)))}" for k in range(6))


def card_achievements(data):
    earned = {a["name"]: a for a in data.get("achievements", [])}
    names = list(earned) + [n for n in KNOWN_ACH if n not in earned]
    names = names[:7]
    c = Card("achievements", W, 300, "GitHub achievements")
    card_title(c, 40, 50, "GitHub Achievements", f"{len(earned)} unlocked")
    slot = (W - 80) / len(names)
    for i, n in enumerate(names):
        cx, cy = 40 + slot * i + slot / 2, 158
        got = n in earned
        col = ACCENTS[i % 4] if got else "#4A4D53"
        inner = (f'<polygon points="{hexagon(cx, cy + 6, 62)}" fill="#000" opacity=".35"/>'
                 f'<polygon points="{hexagon(cx, cy, 62)}" fill="{mix(col, BG, .82) if got else "#16181B"}" stroke="{col}" stroke-width="3"/>'
                 f'<polygon points="{hexagon(cx, cy, 50)}" fill="none" stroke="{col}" stroke-opacity=".35" stroke-width="1.5" stroke-dasharray="3 5"/>'
                 + ach_glyph(n, cx, cy, col if got else "#5A5D63"))
        if got and earned[n].get("tier", 1) > 1:
            t = f"x{earned[n]['tier']}"
            inner += (f'<rect x="{f(cx + 26)}" y="{f(cy - 66)}" width="36" height="22" rx="11" fill="{BUTTER}"/>'
                      + c.text(cx + 44, cy - 50, t, "b7", 13, INK, "middle"))
        if not got:
            inner += (f'<rect x="{f(cx - 9)}" y="{f(cy + 30)}" width="18" height="14" rx="3" fill="#5A5D63"/>'
                      f'<path d="M{f(cx - 5)} {f(cy + 30)}v-4a5 5 0 0 1 10 0v4" fill="none" stroke="#5A5D63" stroke-width="2.4"/>')
        c.add(f'<g class="{"hx" if got else "hl"}" style="animation-delay:{f(i * .18)}s;transform-origin:{f(cx)}px {cy}px">'
              f'<g class="{"fl" if got else ""}" style="animation-delay:{f(2 + i * 1.3)}s;transform-origin:{f(cx)}px {cy}px">{inner}</g></g>')
        c.add(c.text(cx, 260, n, "b7", 15, TEXT if got else "#6A6660", "middle"))
        c.add(c.text(cx, 280, "unlocked" if got else "locked", "m", 11, SAGE if got else "#55524D", "middle"))
    c.a(".hx,.hl{animation:hx 1s cubic-bezier(.2,1.3,.4,1) both}@keyframes hx{from{opacity:0;transform:rotate(-120deg) scale(.3)}}"
        ".fl{animation:fl 9s ease-in-out infinite}@keyframes fl{0%,88%{transform:scaleX(1)}93%{transform:scaleX(-1)}98%,100%{transform:scaleX(1)}}")
    c.save()


# ── 11. project cards ──────────────────────────────────────────────────────
def card_project(i, p):
    col = ACCENTS[i % 4]
    c = Card(f"project-{i + 1}", HALF, 210, f"Project: {p['name']}")
    c.defs.append(f'<clipPath id="pc"><rect x="0" y="0" width="{HALF}" height="210" rx="18"/></clipPath>'
                  '<linearGradient id="sh" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
                  '<stop offset=".5" stop-color="#fff" stop-opacity=".45"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>')
    c.add(f'<g clip-path="url(#pc)"><rect width="{HALF}" height="210" fill="{col}"/>'
          + icon(p["tech"][0], HALF - 70, 120, 190, INK, ' opacity=".09"')
          + f'<rect class="shine" x="-200" y="-20" width="120" height="260" fill="url(#sh)" transform="skewX(-18)"/></g>')
    c.a(".shine{animation:shine 6s ease-in-out infinite}@keyframes shine{0%,60%{transform:skewX(-18deg) translateX(0)}100%{transform:skewX(-18deg) translateX(1100px)}}")
    # repo glyph + name + visibility chip
    c.add(f'<path d="M30 36h14a4 4 0 0 1 4 4v18h-14a4 4 0 0 0-4 4zM30 36v26" fill="none" stroke="{INK}" stroke-width="2.2" stroke-linejoin="round"/>')
    size = 24
    while c.tw(p["name"], "b8", size) > HALF - 170:
        size -= 1
    c.add(c.text(60, 56, p["name"], "b8", size, INK))
    vx = 60 + c.tw(p["name"], "b8", size) + 12
    vw = c.tw(p["visibility"], "m", 12) + 18
    c.add(f'<rect x="{f(vx)}" y="38" width="{f(vw)}" height="24" rx="12" fill="none" stroke="{INK}" stroke-opacity=".55" stroke-width="1.4"/>'
          + c.text(vx + vw / 2, 54, p["visibility"], "m", 12, INK, "middle"))
    lines = wrap(c, p["desc"], "b5", 17, HALF - 70)
    if len(lines) > 2:
        lines = lines[:2]
        while c.tw(lines[1] + "…", "b5", 17) > HALF - 70:
            lines[1] = lines[1].rsplit(" ", 1)[0]
        lines[1] += "…"
    for k, l in enumerate(lines):
        c.add(c.text(30, 98 + k * 25, l, "b5", 17, INK))
    # language pill + tech chips
    lw = c.tw(p["lang"], "m", 13) + 36
    c.add(f'<rect x="30" y="156" width="{f(lw)}" height="30" rx="15" fill="{INK}"/>'
          f'<circle cx="47" cy="171" r="5" fill="{col}"/>' + c.text(58, 176, p["lang"], "m", 13, col))
    x = 30 + lw + 10
    for slug in p["tech"]:
        c.add(f'<rect x="{f(x)}" y="156" width="30" height="30" rx="9" fill="{INK}" fill-opacity=".1" stroke="{INK}" stroke-opacity=".25"/>'
              + icon(slug, x + 15, 171, 16, INK))
        x += 38
    c.save()


# ── 12. link buttons + footer ──────────────────────────────────────────────
LINKEDIN_GLYPH = ('<rect x="-11" y="-11" width="22" height="22" rx="4" fill="none" stroke="{c}" stroke-width="2.2"/>'
                  '<path d="M-6 -1v7M-6 -5.5v.5M-1 6v-7M-1 2c0-2 1.5-3.5 3.5-3.5S6 0 6 2v4" stroke="{c}" stroke-width="2.4" stroke-linecap="round" fill="none"/>')


def card_button(i, link):
    c = Card(f"btn-{link['label'].lower()}", 172, 56, f"{link['label']} link")
    if link["icon"] == "linkedin":
        logo = f'<g transform="translate(36 28)">{LINKEDIN_GLYPH.format(c=TEXT)}</g>'
    else:
        col = "#" + ICONS[link["icon"]]["hex"]
        logo = icon(link["icon"], 36, 28, 22, TEXT if lum(col) < .15 else col)
    c.add(logo + c.text(58, 34, link["label"], "b7", 17, TEXT))
    c.defs.append('<filter id="gl" x="-50%" y="-200%" width="200%" height="500%"><feGaussianBlur stdDeviation="3"/></filter>')
    c.add(f'<g class="ul" style="animation-delay:{f(i * .4)}s"><line x1="24" y1="47" x2="148" y2="47" stroke="{TANG}" stroke-width="4" filter="url(#gl)" opacity=".8"/>'
          f'<line x1="24" y1="47" x2="148" y2="47" stroke="{TANG}" stroke-width="2" stroke-linecap="round"/></g>')
    c.css.append(".ul{transform-origin:86px 47px}")
    c.a(".ul{animation:ul 3s ease-in-out infinite}@keyframes ul{0%,100%{transform:scaleX(.35);opacity:.55}50%{transform:scaleX(1);opacity:1}}")
    c.save()
    return c.name


def card_footer():
    msg = CFG["footer"]
    c = Card("footer", W, 84, "Footer")
    size = 18
    cw = c.tw("M", "m", size)
    tw_ = cw * len(msg)
    x = (W - tw_) / 2
    c.add(c.text(x, 50, msg, "m", size, MUTED))
    n = len(msg)
    if not STATIC:
        c.add(f'<rect class="fov" x="{f(x - 2)}" y="24" width="{f(tw_ + 4)}" height="36" fill="{BG}"/>')
        c.css.append(".fov{transform-box:fill-box;transform-origin:100% 50%}")
        c.a(f".fov{{animation:fov 12s infinite}}@keyframes fov{{0%{{transform:scaleX(1);animation-timing-function:steps({n},end)}}"
            f"40%,88%{{transform:scaleX(0)}}92%,100%{{transform:scaleX(1)}}}}"
            f".fc{{animation:fc 12s infinite,blink 1s step-end infinite}}@keyframes fc{{0%{{transform:translateX(0);animation-timing-function:steps({n},end)}}"
            f"40%,88%{{transform:translateX({f(tw_)}px)}}92%,100%{{transform:translateX(0)}}}}@keyframes blink{{50%{{opacity:0}}}}")
    cx = x + (tw_ if STATIC else 0) + 2
    c.add(f'<rect class="fc" x="{f(cx)}" y="34" width="{f(cw * .6)}" height="22" fill="{TANG}"/>')
    c.save()


# ── main ───────────────────────────────────────────────────────────────────
def main():
    data = load_data()
    avatar = load_avatar(data)
    print(f"data: {data['source']}  contributions={data['total_contributions']}  static={STATIC}")
    card_header(data, avatar)
    card_about(data, avatar)
    card_stack(data)
    card_stats(data)
    card_langs(data)
    card_streak(data)
    card_tetris(data)
    card_activity(data)
    card_trophies(data)
    card_achievements(data)
    for i, p in enumerate(CFG["projects"][:4]):
        card_project(i, p)
    for i, link in enumerate(CFG["links"]):
        card_button(i, link)
    card_footer()
    print("cards:", ", ".join(sorted(p.stem for p in CARDS.glob("*.svg"))))


if __name__ == "__main__":
    main()
