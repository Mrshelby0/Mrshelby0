#!/usr/bin/env python3
"""
The Shelby Times, GitHub Edition.

Prints a fresh "front page" for the profile README every day:
  assets/masthead.svg  animated header with today's date, issue number and a skills ticker
  assets/markets.svg   stats card built from live GitHub data (repos, stars, contributions,
                       streak, a year of activity and top languages)
  README.md            the block between the DISPATCHES markers is replaced with recent activity

Standard library only, so the GitHub Action needs no pip install.
Run locally with sample data:   python scripts/front_page.py --sample
Run with real data:             GITHUB_TOKEN=... python scripts/front_page.py
"""
from __future__ import annotations

import base64
import datetime as dt
import json
import os
import random
import re
import sys
import urllib.request
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

USER = os.environ.get("PROFILE_USER", "Mrshelby0")
ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
FONTS = ASSETS / "fonts"
IST = ZoneInfo("Asia/Kolkata")
FOUNDED = 2023

# Palette (same as the portfolio)
INK, INK2, RULE, RULE2 = "#0b0a08", "#12110e", "#2c2922", "#3d3930"
PAPER, DIM, MUTE = "#efe8da", "#b9b2a3", "#7c766b"
PRESS, UP, DOWN = "#ff4a2e", "#3ddc84", "#ff6b5b"

TICKERS = [
    ("REACT", 98.4), ("TS", 87.1), ("DJANGO", 91.2), ("POSTGRES", 76.5), ("CELERY", 64.8),
    ("REDIS", 58.3), ("TAILWIND", 95.0), ("DOCKER", 61.7), ("PYTHON", 89.9), ("F1", 99.9),
    ("COFFEE", 120.0), ("SLEEP", 12.0, True), ("BUGS", 3.1, True),
]


# ---------------------------------------------------------------- data

def gh(url: str, body: dict | None = None):
    token = os.environ.get("GITHUB_TOKEN")
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode() if body else None,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "shelby-times"},
    )
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


QUERY = """
query($login: String!) {
  user(login: $login) {
    followers { totalCount }
    repositories(ownerAffiliations: OWNER, privacy: PUBLIC, first: 100, isFork: false) {
      totalCount
      nodes {
        stargazerCount
        languages(first: 6, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name color } }
        }
      }
    }
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks { contributionDays { contributionCount date } }
      }
    }
  }
}"""


def fetch_stats() -> dict:
    data = gh("https://api.github.com/graphql", {"query": QUERY, "variables": {"login": USER}})
    if "errors" in data:
        raise RuntimeError(data["errors"])
    u = data["data"]["user"]
    repos = u["repositories"]["nodes"]
    langs: dict[str, list] = {}
    for r in repos:
        for e in r["languages"]["edges"]:
            name = e["node"]["name"]
            langs.setdefault(name, [0, e["node"]["color"] or MUTE])[0] += e["size"]
    cal = u["contributionsCollection"]["contributionCalendar"]
    days = [d for w in cal["weeks"] for d in w["contributionDays"]]
    return {
        "repos": u["repositories"]["totalCount"],
        "stars": sum(r["stargazerCount"] for r in repos),
        "followers": u["followers"]["totalCount"],
        "contributions": cal["totalContributions"],
        "days": [(d["date"], d["contributionCount"]) for d in days],
        "langs": sorted(((n, s, c) for n, (s, c) in langs.items()), key=lambda x: -x[1]),
    }


def fetch_events() -> list[dict]:
    return gh(f"https://api.github.com/users/{USER}/events/public?per_page=60")


def sample_stats() -> dict:
    rnd = random.Random(7)
    today = dt.date.today()
    days = []
    for i in range(364, -1, -1):
        d = today - dt.timedelta(days=i)
        base = 2 + 6 * (1 - i / 365)
        days.append((d.isoformat(), max(0, int(rnd.gauss(base, 3))) if rnd.random() > 0.25 else 0))
    return {
        "repos": 24, "stars": 31, "followers": 48,
        "contributions": sum(c for _, c in days), "days": days,
        "langs": [("JavaScript", 520000, "#f1e05a"), ("TypeScript", 300000, "#3178c6"),
                  ("Python", 260000, "#3572A5"), ("CSS", 120000, "#563d7c"),
                  ("HTML", 90000, "#e34c26"), ("Java", 60000, "#b07219")],
    }


def sample_events() -> list[dict]:
    now = dt.datetime.now(dt.timezone.utc)
    t = lambda h: (now - dt.timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return [
        {"type": "PushEvent", "created_at": t(3), "repo": {"name": f"{USER}/Sparsh-Shelby-Portfolio"}, "payload": {"size": 4}},
        {"type": "CreateEvent", "created_at": t(20), "repo": {"name": f"{USER}/{USER}"}, "payload": {"ref_type": "repository"}},
        {"type": "PullRequestEvent", "created_at": t(50), "repo": {"name": "adamofarch/video_parser"}, "payload": {"action": "opened", "pull_request": {"title": "Add keyword search endpoint"}}},
        {"type": "PushEvent", "created_at": t(75), "repo": {"name": f"{USER}/anime-aveniue"}, "payload": {"size": 2}},
    ]


# ---------------------------------------------------------------- helpers

def font_face(family: str, file: str, weight: int = 400, style: str = "normal") -> str:
    b64 = base64.b64encode((FONTS / file).read_bytes()).decode()
    return (f"@font-face{{font-family:'{family}';font-weight:{weight};font-style:{style};"
            f"src:url(data:font/woff2;base64,{b64}) format('woff2');}}")


def roman(n: int) -> str:
    out = ""
    for v, s in [(10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]:
        while n >= v:
            out += s
            n -= v
    return out


def mono_w(text: str, size: float, tracking: float = 0) -> float:
    """JetBrains Mono is monospaced: every glyph is 0.6em wide."""
    return len(text) * (size * 0.6 + tracking)


def streaks(days: list[tuple[str, int]]) -> tuple[int, int]:
    current = longest = run = 0
    for _, c in days:
        run = run + 1 if c > 0 else 0
        longest = max(longest, run)
    # current streak: count back from today (today may still be 0 without breaking it)
    seq = [c for _, c in days]
    if seq and seq[-1] == 0:
        seq = seq[:-1]
    for c in reversed(seq):
        if c == 0:
            break
        current += 1
    return current, longest


def fmt_int(n: int) -> str:
    return f"{n:,}"


# ---------------------------------------------------------------- masthead

def masthead(now: dt.datetime) -> str:
    rnd = random.Random(now.date().toordinal())  # prices move once a day
    issue = now.timetuple().tm_yday
    vol = roman(now.year - FOUNDED + 1)
    date = now.strftime("%A, %-d %B %Y").upper()

    items = []
    for t in TICKERS:
        sym, base, bear = t[0], t[1], len(t) > 2
        chg = round(rnd.uniform(-3.8, -0.4) if bear else rnd.uniform(-1.2, 3.6), 2)
        price = round(base * (1 + chg / 100), 2)
        items.append((sym, price, chg))

    # build one tape segment, then repeat it so the loop is seamless
    size, gap = 13, 34
    x, parts = 0.0, []
    for sym, price, chg in items:
        up = chg >= 0
        a, b = f"{sym} ", f"{price:.2f} "
        c = f"{'▲' if up else '▼'} {abs(chg):.2f}%"
        parts.append(
            f'<tspan x="{x:.1f}" fill="{PAPER}" font-weight="700">{a}</tspan>'
            f'<tspan fill="{DIM}">{b}</tspan><tspan fill="{UP if up else DOWN}">{c}</tspan>'
        )
        x += mono_w(a + b + c, size) + gap
    seg_w = x
    tape = "".join(parts)

    css = "".join([
        font_face("Fraunces", "fraunces-black.woff2", 900),
        font_face("Fraunces", "fraunces-light-italic.woff2", 300, "italic"),
        font_face("JBMono", "jbmono-regular.woff2", 400),
        font_face("JBMono", "jbmono-bold.woff2", 700),
    ]) + f"""
.serif{{font-family:Fraunces,Georgia,serif}}.mono{{font-family:JBMono,ui-monospace,monospace}}
.strip{{font-size:11.5px;letter-spacing:2.2px;fill:{MUTE}}}
.print{{opacity:0;animation:print .9s cubic-bezier(.2,.7,.2,1) forwards}}
@keyframes print{{from{{opacity:0;transform:translateY(10px)}}to{{opacity:1;transform:none}}}}
.blink{{animation:blink 1.6s ease-in-out infinite}}
@keyframes blink{{50%{{opacity:.2}}}}
.tape{{animation:tape {seg_w / 38:.1f}s linear infinite}}
@keyframes tape{{to{{transform:translateX(-{seg_w:.1f}px)}}}}
.rule{{stroke-dasharray:920;stroke-dashoffset:920;animation:draw 1.2s ease-out .25s forwards}}
@keyframes draw{{to{{stroke-dashoffset:0}}}}
@media (prefers-reduced-motion:reduce){{.print,.tape,.blink,.rule{{animation:none;opacity:1;stroke-dashoffset:0}}}}
"""

    index = [("A1", "Lead story"), ("A2", "Top stories"), ("B1", "Markets"), ("B2", "Dispatches"), ("C1", "Classifieds")]
    index_svg = "".join(
        f'<text x="770" y="{290 + i * 22}" class="mono" font-size="12.5" fill="{DIM}">{escape(lbl)}</text>'
        f'<text x="960" y="{290 + i * 22}" class="mono" font-size="11" fill="{MUTE}" text-anchor="end">{pg}</text>'
        for i, (pg, lbl) in enumerate(index)
    )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="460" viewBox="0 0 1000 460" role="img" aria-labelledby="t d">
<title id="t">The Shelby Times: GitHub Edition</title>
<desc id="d">Sparsh Sharma, full-stack developer. Delhi developer ships news and fintech, end to end.</desc>
<style>{css}</style>
<defs>
  <clipPath id="card"><rect width="1000" height="460" rx="14"/></clipPath>
  <linearGradient id="fadeL"><stop offset="0" stop-color="{INK2}"/><stop offset="1" stop-color="{INK2}" stop-opacity="0"/></linearGradient>
  <linearGradient id="fadeR"><stop offset="0" stop-color="{INK2}" stop-opacity="0"/><stop offset="1" stop-color="{INK2}"/></linearGradient>
</defs>
<g clip-path="url(#card)">
  <rect width="1000" height="460" fill="{INK}"/>

  <!-- edition strip -->
  <text x="40" y="42" class="mono strip">VOL. {vol} · NO. {issue}</text>
  <text x="500" y="42" class="mono strip" text-anchor="middle">GITHUB EDITION · DELHI NCR</text>
  <circle cx="{960 - mono_w('LIVE · ' + date, 11.5, 2.2) - 12:.1f}" cy="38" r="3.5" fill="{PRESS}" class="blink"/>
  <text x="960" y="42" class="mono strip" text-anchor="end" fill="{DIM}">LIVE · {date}</text>
  <line x1="40" y1="58" x2="960" y2="58" stroke="{RULE}"/>

  <!-- nameplate -->
  <text x="500" y="158" class="serif print" font-size="104" font-weight="900" fill="{PAPER}" text-anchor="middle" letter-spacing="-1.5">The Shelby Times</text>
  <text x="500" y="196" class="serif print" style="animation-delay:.15s" font-size="17" font-style="italic" font-weight="300" fill="{DIM}" text-anchor="middle">“All the code that’s fit to ship.”</text>
  <line x1="40" y1="216" x2="960" y2="216" stroke="{RULE2}" class="rule"/>
  <line x1="40" y1="220" x2="960" y2="220" stroke="{RULE2}" class="rule"/>

  <!-- lead story -->
  <g class="print" style="animation-delay:.35s">
    <circle cx="45" cy="253" r="4" fill="{PRESS}" class="blink"/>
    <text x="57" y="257" class="mono" font-size="11.5" font-weight="700" letter-spacing="2.6" fill="{PRESS}">BREAKING</text>
  </g>
  <text x="40" y="306" class="serif print" style="animation-delay:.5s" font-size="44" font-weight="900" fill="{PAPER}" letter-spacing="-.6">Delhi developer ships <tspan font-style="italic" font-weight="300" fill="{PRESS}">news &amp; fintech,</tspan></text>
  <text x="40" y="354" class="serif print" style="animation-delay:.65s" font-size="44" font-weight="900" fill="{PAPER}" letter-spacing="-.6">end to end.</text>
  <text x="300" y="350" class="mono print" style="animation-delay:.8s" font-size="11.5" letter-spacing="1.6" fill="{MUTE}">BY SPARSH SHARMA · FULL-STACK DEVELOPER</text>

  <!-- index -->
  <line x1="740" y1="240" x2="740" y2="360" stroke="{RULE}"/>
  <g class="print" style="animation-delay:.6s">
    <text x="770" y="257" class="mono" font-size="11" letter-spacing="2.4" fill="{MUTE}">INSIDE TODAY</text>
    {index_svg}
  </g>

  <!-- ticker -->
  <rect x="0" y="392" width="1000" height="68" fill="{INK2}"/>
  <line x1="0" y1="392" x2="1000" y2="392" stroke="{RULE}"/>
  <g class="tape">
    <text y="431" class="mono" font-size="{size}" x="0">{tape}</text>
    <g transform="translate({seg_w:.1f} 0)"><text y="431" class="mono" font-size="{size}">{tape}</text></g>
    <g transform="translate({2 * seg_w:.1f} 0)"><text y="431" class="mono" font-size="{size}">{tape}</text></g>
  </g>
  <rect x="0" y="393" width="70" height="67" fill="url(#fadeL)"/>
  <rect x="930" y="393" width="70" height="67" fill="url(#fadeR)"/>
</g>
</svg>"""


# ---------------------------------------------------------------- markets

def markets(stats: dict, now: dt.datetime) -> str:
    days = stats["days"]
    current, longest = streaks(days)

    # weekly totals for the last 52 weeks -> area chart
    weekly = [sum(c for _, c in days[i:i + 7]) for i in range(max(0, len(days) - 364), len(days), 7)]
    cw, ch, cx0, cy0 = 600, 110, 40, 200
    mx = max(weekly) or 1
    pts = [(cx0 + i * cw / (len(weekly) - 1), cy0 + ch - (v / mx) * (ch - 8)) for i, v in enumerate(weekly)]
    line = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    area = f"{line} L{cx0 + cw},{cy0 + ch} L{cx0},{cy0 + ch} Z"
    peak_i = max(range(len(weekly)), key=weekly.__getitem__)
    px, py = pts[peak_i]
    lx, ly = pts[-1]

    # languages bar
    langs = stats["langs"][:6]
    total = sum(s for _, s, _ in langs) or 1
    bx, bw, by = 690, 270, 214
    bar, legend, x = [], [], bx
    for i, (name, size, color) in enumerate(langs):
        w = bw * size / total
        bar.append(f'<rect x="{x:.1f}" y="{by}" width="{max(w - 2, 1):.1f}" height="10" fill="{color}"/>')
        x += w
        lyy = by + 36 + (i // 2) * 22
        lxx = bx + (i % 2) * 140
        legend.append(
            f'<circle cx="{lxx + 4}" cy="{lyy - 4}" r="4" fill="{color}"/>'
            f'<text x="{lxx + 14}" y="{lyy}" class="mono" font-size="12" fill="{DIM}">{escape(name)}</text>'
            f'<text x="{lxx + 128}" y="{lyy}" class="mono" font-size="11" fill="{MUTE}" text-anchor="end">{size / total * 100:.0f}%</text>'
        )

    cells = [
        ("CONTRIBUTIONS", fmt_int(stats["contributions"]), "last 12 months"),
        ("CURRENT STREAK", f"{current}d", f"best {longest}d"),
        ("PUBLIC REPOS", fmt_int(stats["repos"]), f"{fmt_int(stats['followers'])} followers"),
        ("STARS EARNED", fmt_int(stats["stars"]), "across all repos"),
    ]
    cell_svg = []
    for i, (label, value, note) in enumerate(cells):
        x0 = 40 + i * 235
        sep = f'<line x1="{x0 - 20}" y1="88" x2="{x0 - 20}" y2="158" stroke="{RULE}"/>' if i else ""
        cell_svg.append(f"""{sep}<g class="print" style="animation-delay:{.1 + i * .12:.2f}s">
  <text x="{x0}" y="100" class="mono" font-size="11" letter-spacing="2" fill="{MUTE}">{label}</text>
  <text x="{x0}" y="142" class="serif" font-size="40" font-weight="700" fill="{PAPER}">{value}</text>
  <text x="{x0}" y="162" class="mono" font-size="11.5" fill="{UP}">▲ {escape(note)}</text>
</g>""")

    css = "".join([
        font_face("Fraunces", "fraunces-black.woff2", 900),
        font_face("Fraunces", "fraunces-bold.woff2", 700),
        font_face("JBMono", "jbmono-regular.woff2", 400),
        font_face("JBMono", "jbmono-bold.woff2", 700),
    ]) + """
.serif{font-family:Fraunces,Georgia,serif}.mono{font-family:JBMono,ui-monospace,monospace}
.print{opacity:0;animation:print .8s cubic-bezier(.2,.7,.2,1) forwards}
@keyframes print{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
.line{stroke-dasharray:1;stroke-dashoffset:1;animation:draw 2.2s cubic-bezier(.4,0,.2,1) .5s forwards}
@keyframes draw{to{stroke-dashoffset:0}}
.area{opacity:0;animation:fade 1s ease 1.6s forwards}
@keyframes fade{to{opacity:1}}
.pulse{transform-origin:center;transform-box:fill-box;animation:pulse 1.8s ease-in-out infinite}
@keyframes pulse{50%{transform:scale(1.9);opacity:.35}}
@media (prefers-reduced-motion:reduce){.print,.line,.area,.pulse{animation:none;opacity:1;stroke-dashoffset:0}}
"""
    stamp = now.strftime("%-d %b %Y, %H:%M IST")
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="350" viewBox="0 0 1000 350" role="img" aria-labelledby="t d">
<title id="t">Markets: GitHub activity for {USER}</title>
<desc id="d">{stats['contributions']} contributions in the last year, current streak {current} days, {stats['repos']} public repositories, {stats['stars']} stars.</desc>
<style>{css}</style>
<defs><clipPath id="card"><rect width="1000" height="350" rx="14"/></clipPath>
<linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{UP}" stop-opacity=".22"/><stop offset="1" stop-color="{UP}" stop-opacity="0"/></linearGradient></defs>
<g clip-path="url(#card)">
<rect width="1000" height="350" fill="{INK}"/>
<text x="40" y="52" class="serif" font-size="30" font-weight="900" fill="{PAPER}">Markets</text>
<text x="960" y="50" class="mono" font-size="11" letter-spacing="2" fill="{MUTE}" text-anchor="end">CLOSING FIGURES · {escape(stamp.upper())}</text>
<line x1="40" y1="66" x2="960" y2="66" stroke="{PAPER}" stroke-width="2"/>
{''.join(cell_svg)}
<line x1="40" y1="182" x2="960" y2="182" stroke="{RULE}"/>
<text x="40" y="204" class="mono" font-size="11" letter-spacing="2" fill="{MUTE}">CONTRIBUTIONS · WEEKLY · 52 WEEKS</text>
<path d="{area}" fill="url(#g)" class="area"/>
<path d="{line}" pathLength="1" fill="none" stroke="{UP}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" class="line"/>
<g class="area"><line x1="{px:.1f}" y1="{py - 6:.1f}" x2="{px:.1f}" y2="{py - 18:.1f}" stroke="{MUTE}"/>
<text x="{px:.1f}" y="{py - 23:.1f}" class="mono" font-size="10.5" fill="{DIM}" text-anchor="middle">peak {weekly[peak_i]}</text></g>
<circle cx="{lx:.1f}" cy="{ly:.1f}" r="4" fill="{UP}" class="pulse"/>
<circle cx="{lx:.1f}" cy="{ly:.1f}" r="3.5" fill="{UP}"/>
<line x1="665" y1="196" x2="665" y2="316" stroke="{RULE}"/>
<text x="{bx}" y="204" class="mono" font-size="11" letter-spacing="2" fill="{MUTE}">MOST TRADED LANGUAGES</text>
<g class="print" style="animation-delay:.6s">{''.join(bar)}{''.join(legend)}</g>
</g>
</svg>"""


# ---------------------------------------------------------------- dispatches

def describe(e: dict) -> str | None:
    repo = e["repo"]["name"]
    link = f"[`{repo.split('/')[-1] if repo.startswith(USER + '/') else repo}`](https://github.com/{repo})"
    p, t = e.get("payload", {}), e["type"]
    if t == "PushEvent":
        n = p.get("size") or len(p.get("commits", [])) or 1
        return f"Pushed {n} commit{'s' if n != 1 else ''} to {link}"
    if t == "CreateEvent" and p.get("ref_type") == "repository":
        return f"Launched a new repository, {link}"
    if t == "PullRequestEvent" and p.get("action") in ("opened", "closed"):
        verb = "Merged" if p.get("pull_request", {}).get("merged") else ("Opened" if p["action"] == "opened" else "Closed")
        title = escape(p.get("pull_request", {}).get("title", "")[:70])
        return f"{verb} a pull request in {link}: *{title}*"
    if t == "ReleaseEvent":
        return f"Published release **{escape(p.get('release', {}).get('tag_name', ''))}** of {link}"
    if t == "IssuesEvent" and p.get("action") == "opened":
        return f"Filed an issue in {link}"
    if t == "PullRequestReviewEvent":
        return f"Reviewed a pull request in {link}"
    return None


def dispatches(events: list[dict]) -> str:
    lines, seen = [], set()
    for e in events:
        text = describe(e)
        if not text:
            continue
        day = dt.datetime.strptime(e["created_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc).astimezone(IST)
        key = (text, day.date())
        if key in seen:
            continue
        seen.add(key)
        lines.append(f"- `{day.strftime('%d %b').upper()}` {text}")
        if len(lines) == 6:
            break
    return "\n".join(lines) or "- `QUIET DAY` The newsroom is heads-down. Check back tomorrow."


def update_readme(block: str) -> None:
    path = ROOT / "README.md"
    text = path.read_text(encoding="utf-8")
    new = re.sub(
        r"(<!-- DISPATCHES:START -->).*?(<!-- DISPATCHES:END -->)",
        lambda m: f"{m.group(1)}\n{block}\n{m.group(2)}",
        text,
        flags=re.S,
    )
    path.write_text(new, encoding="utf-8")


# ---------------------------------------------------------------- main

def main() -> None:
    sample = "--sample" in sys.argv
    now = dt.datetime.now(IST)
    stats = sample_stats() if sample else fetch_stats()
    events = sample_events() if sample else fetch_events()
    (ASSETS / "masthead.svg").write_text(masthead(now), encoding="utf-8")
    (ASSETS / "markets.svg").write_text(markets(stats, now), encoding="utf-8")
    update_readme(dispatches(events))
    print(f"Printed edition {now:%Y-%m-%d}: {stats['contributions']} contributions, {stats['repos']} repos.")


if __name__ == "__main__":
    main()
