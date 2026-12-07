"""Pieces shared by the page builders (build_stories.py and build_insights.py): the page head, header, footer,
closing callout, compass mark, Organization structured data and robots.txt.

The header shows the Insights menu link, and robots.txt lists the Insights sitemap, only while at least one
article data file exists in _insights/ (see has_insights()).
"""
import html
import json
import os
import stat
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Windows reparse tags of a symbolic link and of a junction (a junction is not a symlink to Python's is_symlink()).
_LINK_TAGS = (0xA000000C, 0xA0000003)


def is_link(p):
    """True when p itself is a symbolic link or a Windows junction (never follows it)."""
    try:
        st = os.lstat(p)
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(st.st_mode) or getattr(st, "st_reparse_tag", 0) in _LINK_TAGS


def safe_path(p):
    """p, after checking that neither p nor any folder between ROOT and p is a link. Every write and delete goes
    through this: a link in the repository must never let the builders write or delete outside it."""
    p = Path(p)
    rel = p.relative_to(ROOT)  # ValueError for a path outside the repository
    cur = ROOT
    for part in rel.parts:
        cur = cur / part
        if is_link(cur):
            sys.exit(f"refused: {cur.relative_to(ROOT).as_posix()} is a symbolic link or junction; nothing written")
    return p


def refuse_links(paths):
    """Stops the build, before anything is written, when any of paths, a folder above one of them, or anything
    inside one of them is a symbolic link or junction."""
    found = []
    for p in paths:
        p = Path(p)
        cur = ROOT
        for part in p.relative_to(ROOT).parts:
            cur = cur / part
            if is_link(cur):
                found.append(cur)
                break
        else:
            if p.is_dir():
                for dirpath, dirnames, filenames in os.walk(p):
                    for name in dirnames + filenames:
                        q = Path(dirpath) / name
                        if is_link(q):
                            found.append(q)
                    dirnames[:] = [d for d in dirnames if not is_link(Path(dirpath) / d)]
    if found:
        names = ", ".join(sorted({f.relative_to(ROOT).as_posix() for f in found}))
        sys.exit(f"refused: symbolic links or junctions where the build writes ({names}); nothing written")
SITE = "https://bombridgegroup.com"
OG_IMAGE = f"{SITE}/assets/og/og-image.png"
# The team area's own address (team.bombridgegroup.com) has no DNS record yet; switch back when it does.
TEAM_LOGIN = "https://bombridge-team.vercel.app/"

E = html.escape


def has_insights(root=None):
    """True when at least one article data file exists (decides the menu link and the robots.txt line)."""
    return any((Path(root or ROOT) / "_insights").glob("*.json"))


def ld_json(data):
    """JSON-LD for a <script> block: <, > and & are written as \\u escapes, so no text can close the script tag."""
    s = json.dumps(data, ensure_ascii=False)
    return s.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")


def head(title, description, canonical, depth, extra_ld, og_image=OG_IMAGE, og_type="article",
         extra_meta=(), og_image_size=(1200, 630)):
    root = "../" * depth
    ld = "\n".join(f'<script type="application/ld+json">\n{ld_json(x)}\n</script>' for x in extra_ld)
    meta = "".join(f'\n<meta name="{E(name)}" content="{E(content)}">' for name, content in extra_meta)
    w, h = og_image_size
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{E(title)}</title>
<meta name="description" content="{E(description)}">
<meta name="theme-color" content="#003763">
<link rel="canonical" href="{canonical}">
<link rel="icon" href="{root}assets/logo/favicon.svg" type="image/svg+xml">

<meta property="og:type" content="{E(og_type)}">
<meta property="og:site_name" content="BOM Bridge Group">
<meta property="og:title" content="{E(title)}">
<meta property="og:description" content="{E(description)}">
<meta property="og:url" content="{canonical}">
<meta property="og:image" content="{E(og_image)}">
<meta property="og:image:width" content="{w}">
<meta property="og:image:height" content="{h}">
<meta name="twitter:card" content="summary_large_image">{meta}

{ld}

<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Barlow+Semi+Condensed:wght@400;500;600;700&family=Carlito:ital,wght@0,400;0,700;1,400&display=swap" rel="stylesheet">
<link rel="stylesheet" href="{root}css/tokens.css">
<link rel="stylesheet" href="{root}css/main.css">
</head>
<body>

<a class="skip" href="#top">Skip to content</a>
"""


MARK = """<svg viewBox="-13 -4 90 61.5" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="BOM Bridge Group compass mark"{style}>
        <path d="M54 28 H59.5 M10 28 H4.5 M32 3.5 V-2 M32 50 V55.5" stroke="{tick}" stroke-width="1.4" fill="none"/>
        <path d="M51.05 17 L55.82 14.25 M43 8.95 L45.75 4.18 M21 8.95 L18.25 4.18 M12.95 17 L8.18 14.25 M51.05 39 L55.82 41.75 M43 47.05 L45.75 51.82 M21 47.05 L18.25 51.82 M12.95 39 L8.18 41.75" stroke="{tick}" stroke-width="1.4" fill="none"/>
        <text x="-9.5" y="33" font-family="Bahnschrift,'Barlow Semi Condensed',sans-serif" font-size="14.3" font-weight="700" fill="#71B7E4">W</text>
        <text x="62" y="33" font-family="Bahnschrift,'Barlow Semi Condensed',sans-serif" font-size="14.3" font-weight="700" fill="#71B7E4">E</text>
        <path d="M9 28 H55" stroke="{bridge}" stroke-width="3.4" fill="none"/>
        <path d="M32 6 V43.1" stroke="{bridge}" stroke-width="3"/>
        <path d="M32 12 L13 28" stroke="{bridge}" stroke-width="1.8" fill="none"/>
        <path d="M32 12 L51 28" stroke="{bridge}" stroke-width="1.8" fill="none"/>
      </svg>"""


def header(depth, stories):
    """stories: the STORIES list from build_stories.py (slug and menu label of each)."""
    root = "../" * depth
    items = "\n".join(f'          <a href="{root}success-stories/{s["slug"]}/">{E(s["menu"])}</a>' for s in stories)
    insights = f'      <a class="nav-insights" href="{root}insights/">Insights</a>\n' if has_insights() else ""
    return f"""
<header class="topbar">
  <div class="topbar-inner">
    <a class="brand" href="{root}" aria-label="BOM Bridge Group, home">
      {MARK.format(style="", tick="#B8DBF1", bridge="#0067B1")}
      <span class="brand-text">
        <span class="brand-name">BOM Bridge</span>
        <span class="brand-sub">Group</span>
      </span>
    </a>
    <button class="btn btn--secondary nav-toggle" aria-expanded="false" aria-controls="site-nav">Menu</button>
    <nav class="nav" id="site-nav" aria-label="Main">
      <a href="{root}#problem">Problem</a>
      <a href="{root}#how">How we work</a>
      <a href="{root}#team">Team</a>
      <a href="{root}#network">Network</a>
      <a href="{root}#clients">Clients</a>
      <div class="nav-dd">
        <button class="nav-dd-toggle" type="button" aria-expanded="false" aria-controls="nav-stories">Success stories
          <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><path d="M2 4.5 L6 8.5 L10 4.5" fill="none" stroke="currentColor" stroke-width="1.8"/></svg>
        </button>
        <div class="nav-dd-panel" id="nav-stories" hidden>
{items}
          <a href="{root}success-stories/">All success stories</a>
        </div>
      </div>
{insights}      <a class="btn btn--secondary nav-login" href="{TEAM_LOGIN}">Team login</a>
      <a class="btn" href="{root}#connect">Connect with us</a>
    </nav>
  </div>
</header>
"""


def footer(depth):
    root = "../" * depth
    return f"""
<footer class="footer">
  <div class="wrap">
    <div class="footer-inner">
      <div class="brand" aria-label="BOM Bridge Group">
        {MARK.format(style=' style="height:40px;width:auto"', tick="rgba(184,219,241,0.45)", bridge="#FFFFFF")}
        <span class="brand-text">
          <span class="brand-name">BOM Bridge</span>
          <span class="brand-sub">Group</span>
        </span>
      </div>
      <div class="footer-labels">
        <span>© 2026 BOM Bridge Group</span>
        <span>Benchmark · Negotiate · Verify, On the ground in China</span>
        <a class="footer-login" href="{TEAM_LOGIN}">Team login</a>
      </div>
    </div>
  </div>
</footer>

<script src="{root}js/site.js"></script>
</body>
</html>
"""


DEFAULT_CTA = ("Planning a hardware project in China?",
               "Talk to us about finding and evaluating the right manufacturing partner.")


def cta(depth, text=DEFAULT_CTA):
    root = "../" * depth
    heading, line = text
    return f"""    <div class="callout story-cta">
      <div>
        <h3>{E(heading)}</h3>
        <p>{E(line)}</p>
      </div>
      <a class="btn btn--on-dark" href="{root}#connect">Get your 48-hour benchmark</a>
    </div>
"""


def org():
    return {"@type": "Organization", "name": "BOM Bridge Group", "url": f"{SITE}/",
            "logo": f"{SITE}/assets/logo/compass-blue.png"}


def write_robots():
    lines = f"User-agent: *\nAllow: /\n\nSitemap: {SITE}/sitemap.xml\n"
    if has_insights():
        lines += f"Sitemap: {SITE}/insights/sitemap.xml\n"
    safe_path(ROOT / "robots.txt").write_text(lines, encoding="utf-8")
