"""Builds the Insights pages from the article data files in _insights/, and rebuilds everything that depends on
whether any article exists: the Success stories pages (their menu), the menu link in index.html, robots.txt and
llms.txt.

Run from the repo root:  python tools/build_insights.py      (Python 3.11+, standard library only)
It also runs tools/build_stories.py, so this one command rebuilds every generated page.

Writes:   insights/index.html, insights/<slug>/index.html, insights/sitemap.xml, llms.txt, robots.txt,
          the success-stories pages, and the region between <!-- insights-nav --> and <!-- /insights-nav -->
          in index.html.
Removes:  insights/<slug>/ and assets/insights/<slug>/ for every slug that no longer has a data file (take-down);
          with no data files at all, the whole insights/ folder, the menu link and the robots.txt line go too.
Nothing is written when any data file is invalid: the errors are listed and the run stops.
Nothing is written either when any output path above (or a folder above it, or anything inside it) is a symbolic
link or junction: the build never writes or deletes through a link.

To look at the layout with the sample article without publishing it:
    python tools/preview_insights.py
(it copies the site to a temporary folder, puts tools/fixtures/*.json in that copy's _insights/ and builds there).

ACCEPTED DATA FILE: _insights/<slug>.json, UTF-8, one article per file, the file name must be the slug.
Every text value is plain text (it is HTML-escaped on the page); no HTML or Markdown is interpreted.
{
  "slug": "lower-case-words-with-hyphens",      # [a-z0-9-], at most 70 characters, same as the file name
  "kind": "article" | "guide" | "faq",
  "title": "...",                               # h1, card title, JSON-LD headline (up to 200)
  "short": "...",                               # optional: breadcrumb label (defaults to the title)
  "seo_title": "...",                           # <title> and og:title (up to 120)
  "description": "...",                         # meta description and the sub line under the h1 (up to 320)
  "excerpt": "...",                             # text on the index card (up to 800)
  "reading_minutes": 6,                         # integer 1 to 90
  "date_published": "YYYY-MM-DD",
  "date_modified": "YYYY-MM-DD",                # not earlier than date_published
  "author": "BOM Bridge Group",
  "author_title": null,                         # or a job title: the author is then a Person in the JSON-LD
  "target_query": "...",                        # optional, not shown on the page
  "content_hash": "<hex>",                      # 8 to 128 hex characters, written to <meta name="content-hash">
  "card": {"file": "card.png", "alt": "...", "width": 1200, "height": 1200} | null,
                                                # the image sits at assets/insights/<slug>/<file> (the publisher
                                                # puts it there; this script only links to it)
  "blocks": [                                   # same block format as the content system (lib/insights-content.ts)
    {"type": "h2", "id": "optional-anchor", "content": [{"text": "Heading"}]},
    {"type": "h3", "content": [{"text": "Sub heading"}]},
    {"type": "p",  "content": [{"text": "Plain text, "}, {"text": "a link", "href": "https://example.com/"}, {"text": "."}]},
    {"type": "ul", "items": [[{"text": "First point"}], [{"text": "Second point"}]]},   # lists: an extension,
    {"type": "ol", "items": [[{"text": "Step one"}], [{"text": "Step two"}]]},          # 2 to 8 inline-content items
    {"type": "table", "caption": "Comparison", "columns": ["A", "B"], "rows": [["a1", "b1"]]},
    {"type": "stats", "items": [{"value": "43%", "label": "Illustrative saving"}, {"value": "2", "label": "Options"}]},
    {"type": "steps", "items": [{"title": "Compare", "text": "..."}, {"title": "Check", "text": "..."},
                              {"title": "Decide", "text": "..."}]},
    {"type": "callout", "content": [{"text": "A short note."}]}
  ],
  "faq": [{"q": "...", "a": "..."}] | null,     # shown as "Common questions" unless an h2 already holds them
  "sources_line": "Sources: ..., consulted November 2026."   # optional
}
Links (href) render only when they are http(s)://, mailto:, a site path starting with a single / or an in-page #
anchor (the content system's safeHref); any other href is shown as plain text. Links to other sites open in a new
tab with rel="noopener".
Unknown block and item keys and control characters are rejected. At most four visual blocks per article:
table (optional caption 1-120 characters, 2-4 columns of 1-40 characters, 1-8 matching rows of 1-160 character cells),
stats (2-4 items, value 1-14 and label 1-90 characters), steps (3-5 items, title 1-60 and text 1-220 characters),
callout (paragraph inline format, 1-400 characters of text in total). Lists do not count towards this limit.
"""
import sys

sys.dont_write_bytecode = True  # keep tools/__pycache__ out of the repo

import json
import re
import shutil
from datetime import date

import build_stories
from site_common import (DEFAULT_CTA, E, OG_IMAGE, ROOT, SITE, cta, footer, head, header, is_link, org, refuse_links,
                         safe_path, write_robots)

DATA = ROOT / "_insights"
OUT = ROOT / "insights"
ASSETS = ROOT / "assets" / "insights"

KINDS = ("article", "guide", "faq")
VISUAL_TYPES = ("table", "stats", "steps", "callout")
BLOCK_TYPES = ("p", "h2", "h3", "ul", "ol") + VISUAL_TYPES
CONTROL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]")
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,99}$")
HASH_RE = re.compile(r"^[0-9a-f]{8,128}$")
FILE_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,120}$", re.I)
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")
# h2 texts that mean the blocks already hold the questions, so the faq list is not shown a second time
FAQ_HEADINGS = {"common questions", "questions", "frequently asked questions", "faq", "faqs"}
INDEX_SUB = "Practical guides to sourcing and manufacturing hardware in China."
INDEX_DESCRIPTION = "Practical guides from BOM Bridge Group to sourcing and manufacturing hardware in China."


# ---------- Reading and checking the data ----------

def safe_href(href):
    """Port of safeHref in the content system (lib/content/links.ts)."""
    if not isinstance(href, str) or not href:
        return None
    h = href.strip()
    if "\\" in h:
        return None
    if re.match(r"^(https?://|mailto:)", h, re.I) or (h.startswith("/") and not h.startswith("//")) or h.startswith("#"):
        return h
    return None


def is_text(v, most=100_000):
    return isinstance(v, str) and v.strip() != "" and len(v) <= most and not CONTROL_RE.search(v)


def is_day(v):
    if not isinstance(v, str) or not re.match(r"^\d{4}-\d{2}-\d{2}$", v):
        return False
    try:
        date.fromisoformat(v)
        return True
    except ValueError:
        return False


def check_keys(value, allowed, at, errors):
    unknown = sorted(set(value) - set(allowed))
    if unknown:
        errors.append(f"{at}: unknown keys: {', '.join(unknown)}")


def check_text(value, most, at, errors):
    if not is_text(value, most):
        errors.append(f"{at}: non-empty text up to {most} characters, without control characters")


def check_inline(content, at, errors):
    if not isinstance(content, list) or not content:
        errors.append(f"{at}: non-empty list of {{text, href?}} required")
        return
    for j, c in enumerate(content):
        if not isinstance(c, dict) or not isinstance(c.get("text"), str):
            errors.append(f"{at}[{j}].text: string required")
            continue
        check_keys(c, ("text", "href"), f"{at}[{j}]", errors)
        if CONTROL_RE.search(c["text"]):
            errors.append(f"{at}[{j}].text: control characters are not allowed")
        href = c.get("href")
        if href is not None:
            if not isinstance(href, str):
                errors.append(f"{at}[{j}].href: string required")
            elif CONTROL_RE.search(href):
                errors.append(f"{at}[{j}].href: control characters are not allowed")


def check_block(b, at, errors):
    if not isinstance(b, dict) or b.get("type") not in BLOCK_TYPES:
        errors.append(f"{at}.type: one of {', '.join(BLOCK_TYPES)}")
        return
    t = b["type"]
    if t in ("p", "h2", "h3", "callout"):
        allowed = ("type", "content") if t == "callout" else ("type", "id", "content")
    elif t == "table":
        allowed = ("type", "caption", "columns", "rows")
    else:
        allowed = ("type", "id", "items") if t in ("ul", "ol") else ("type", "items")
    check_keys(b, allowed, at, errors)
    if "id" in allowed and b.get("id") is not None:
        if not (isinstance(b["id"], str) and ID_RE.fullmatch(b["id"])):
            errors.append(f"{at}.id: lower-case letters, digits and hyphens")
    if t in ("p", "h2", "h3", "callout"):
        before = len(errors)
        check_inline(b.get("content"), f"{at}.content", errors)
        if t == "callout" and len(errors) == before:
            check_text(plain(b["content"]), 400, f"{at}.content", errors)
    elif t == "table":
        if "caption" in b:
            check_text(b["caption"], 120, f"{at}.caption", errors)
        columns = b.get("columns")
        if not isinstance(columns, list) or not 2 <= len(columns) <= 4:
            errors.append(f"{at}.columns: 2 to 4 column headings required")
        if isinstance(columns, list):
            for j, column in enumerate(columns):
                check_text(column, 40, f"{at}.columns[{j}]", errors)
        rows = b.get("rows")
        if not isinstance(rows, list) or not 1 <= len(rows) <= 8:
            errors.append(f"{at}.rows: 1 to 8 rows required")
        if isinstance(rows, list):
            for j, row in enumerate(rows):
                row_at = f"{at}.rows[{j}]"
                if not isinstance(row, list):
                    errors.append(f"{row_at}: list of cells required")
                    continue
                if isinstance(columns, list) and len(row) != len(columns):
                    errors.append(f"{row_at}: exactly {len(columns)} cells required")
                for k, cell in enumerate(row):
                    check_text(cell, 160, f"{row_at}[{k}]", errors)
    else:
        items = b.get("items")
        least, most = (3, 5) if t == "steps" else (2, 4) if t == "stats" else (2, 8)
        if not isinstance(items, list) or not least <= len(items) <= most:
            errors.append(f"{at}.items: {least} to {most} items required")
        if not isinstance(items, list):
            return
        for j, item in enumerate(items):
            item_at = f"{at}.items[{j}]"
            if t in ("ul", "ol"):
                check_inline(item, item_at, errors)
                continue
            if not isinstance(item, dict):
                errors.append(f"{item_at}: object required")
                continue
            fields = (("value", 14), ("label", 90)) if t == "stats" else (("title", 60), ("text", 220))
            check_keys(item, [key for key, _ in fields], item_at, errors)
            for key, limit in fields:
                check_text(item.get(key), limit, f"{item_at}.{key}", errors)


def check_article(a, name):
    errors = []
    if not isinstance(a, dict):
        return [f"{name}: JSON object required"]
    slug = a.get("slug")
    if not (isinstance(slug, str) and SLUG_RE.match(slug) and len(slug) <= 70):
        errors.append(f"{name}.slug: lower-case words joined by hyphens, at most 70 characters")
    elif name != f"{slug}.json":
        errors.append(f"{name}: the file name must be {slug}.json")
    if a.get("kind") not in KINDS:
        errors.append(f"{name}.kind: one of {', '.join(KINDS)}")
    for key, most in (("title", 200), ("seo_title", 120), ("description", 320), ("excerpt", 800), ("author", 200)):
        if not is_text(a.get(key), most):
            errors.append(f"{name}.{key}: non-empty text up to {most} characters")
    for key in ("short", "author_title", "target_query", "sources_line"):
        if a.get(key) is not None and not is_text(a.get(key), 2000):
            errors.append(f"{name}.{key}: non-empty text or null")
    rm = a.get("reading_minutes")
    if not (isinstance(rm, int) and not isinstance(rm, bool) and 1 <= rm <= 90):
        errors.append(f"{name}.reading_minutes: whole number 1 to 90")
    for key in ("date_published", "date_modified"):
        if not is_day(a.get(key)):
            errors.append(f"{name}.{key}: YYYY-MM-DD date")
    if is_day(a.get("date_published")) and is_day(a.get("date_modified")) and a["date_modified"] < a["date_published"]:
        errors.append(f"{name}.date_modified: earlier than date_published")
    if not (isinstance(a.get("content_hash"), str) and HASH_RE.match(a["content_hash"])):
        errors.append(f"{name}.content_hash: 8 to 128 lower-case hex characters")
    card = a.get("card")
    if card is not None:
        if not isinstance(card, dict):
            errors.append(f"{name}.card: object or null")
        else:
            f = card.get("file")
            if not (isinstance(f, str) and FILE_RE.match(f) and f.lower().endswith(IMAGE_EXT)):
                errors.append(f"{name}.card.file: a .png, .jpg or .webp file name")
            if not is_text(card.get("alt"), 500):
                errors.append(f"{name}.card.alt: non-empty text")
            if card.get("placement", "aside") not in ("aside", "body"):
                errors.append(f"{name}.card.placement: aside or body")
            for key in ("width", "height"):
                v = card.get(key)
                if not (isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 10000):
                    errors.append(f"{name}.card.{key}: whole number of pixels")
    blocks = a.get("blocks")
    if not isinstance(blocks, list) or not blocks:
        errors.append(f"{name}.blocks: non-empty list required")
    else:
        for i, b in enumerate(blocks):
            check_block(b, f"{name}.blocks[{i}]", errors)
        if sum(isinstance(b, dict) and b.get("type") in VISUAL_TYPES for b in blocks) > 4:
            errors.append(f"{name}.blocks: at most 4 table, stats, steps or callout blocks in total")
    faq = a.get("faq")
    if faq is not None:
        if not isinstance(faq, list):
            errors.append(f"{name}.faq: list or null")
        else:
            for i, f in enumerate(faq):
                if not (isinstance(f, dict) and is_text(f.get("q"), 500) and is_text(f.get("a"), 5000)):
                    errors.append(f"{name}.faq[{i}]: {{q, a}} text required")
    return errors


def load_articles():
    articles, errors = [], []
    for path in sorted(DATA.glob("*.json")):
        if is_link(path):
            errors.append(f"{path.name}: a symbolic link")
            continue
        try:
            a = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            errors.append(f"{path.name}: not valid JSON ({exc})")
            continue
        found = check_article(a, path.name)
        errors += found
        if not found:
            articles.append(a)
    if errors:
        sys.exit("Insights not built, fix these first:\n  " + "\n  ".join(errors))
    # newest first, then by slug, so the order never depends on the file system
    articles.sort(key=lambda a: a["slug"])
    articles.sort(key=lambda a: a["date_published"], reverse=True)
    return articles


# ---------- Rendering ----------

def long_date(iso):
    d = date.fromisoformat(iso)
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def plain(content):
    return "".join(c["text"] for c in content)


def inline(content):
    out = []
    for c in content:
        href = safe_href(c.get("href"))
        if href is None:
            out.append(E(c["text"]))
        elif re.match(r"^https?://", href, re.I) and not re.match(rf"^{re.escape(SITE)}(/|$)", href, re.I):
            out.append(f'<a href="{E(href)}" rel="noopener" target="_blank">{E(c["text"])}</a>')
        else:
            out.append(f'<a href="{E(href)}">{E(c["text"])}</a>')
    return "".join(out)


def anchor(text, used):
    base = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60].strip("-") or "section"
    name, n = base, 2
    while name in used:
        name, n = f"{base}-{n}", n + 1
    used.add(name)
    return name


def article_url(a):
    return f"{SITE}/insights/{a['slug']}/"


def card_url(a):
    return f"{SITE}/assets/insights/{a['slug']}/{a['card']['file']}" if a.get("card") else None


def faq_shown(a):
    """The faq list is shown unless the blocks already have a questions heading of their own."""
    if not a.get("faq"):
        return False
    return not any(b["type"] == "h2" and plain(b["content"]).strip().lower().rstrip(":") in FAQ_HEADINGS
                   for b in a["blocks"])


def build_article(a):
    depth = 2
    root = "../" * depth
    url = article_url(a)
    short = a.get("short") or a["title"]
    image = card_url(a) or OG_IMAGE
    if a.get("author_title"):
        author = {"@type": "Person", "name": a["author"], "jobTitle": a["author_title"], "worksFor": org()}
    elif a["author"] == "BOM Bridge Group":
        author = org()
    else:
        author = {"@type": "Organization", "name": a["author"]}
    ld = [{"@context": "https://schema.org", "@type": "Article", "headline": a["title"], "description": a["description"],
           "inLanguage": "en", "mainEntityOfPage": url, "image": image, "author": author, "publisher": org(),
           "datePublished": a["date_published"], "dateModified": a["date_modified"]}]
    if a.get("faq"):
        ld.append({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": f["q"], "acceptedAnswer": {"@type": "Answer", "text": f["a"]}} for f in a["faq"]]})
    ld.append({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "Home", "item": f"{SITE}/"},
        {"@type": "ListItem", "position": 2, "name": "Insights", "item": f"{SITE}/insights/"},
        {"@type": "ListItem", "position": 3, "name": short, "item": url}]})

    used, toc, body = {"common-questions"}, [], []
    for b in a["blocks"]:
        t = b["type"]
        if t == "h2":
            text = plain(b["content"])
            hid = b["id"] if b.get("id") and b["id"] not in used else anchor(text, used)
            used.add(hid)
            toc.append((hid, text))
            body.append(f'        <h2 id="{hid}">{inline(b["content"])}</h2>')
        elif t == "h3":
            body.append(f"        <h3>{inline(b['content'])}</h3>")
        elif t == "p":
            body.append(f"        <p>{inline(b['content'])}</p>")
        elif t in ("ul", "ol"):
            items = "\n".join(f"          <li>{inline(item)}</li>" for item in b["items"])
            body.append(f"        <{t}>\n{items}\n        </{t}>")
        elif t == "table":
            caption = f'\n            <caption>{E(b["caption"])}</caption>' if "caption" in b else ""
            columns = "".join(f'<th scope="col">{E(column)}</th>' for column in b["columns"])
            rows = "\n".join("              <tr>" + "".join(f"<td>{E(cell)}</td>" for cell in row) + "</tr>"
                             for row in b["rows"])
            body.append(f'        <div class="insight-table" tabindex="0">\n'
                        f'          <table>{caption}\n'
                        f'            <thead><tr>{columns}</tr></thead>\n'
                        f'            <tbody>\n{rows}\n            </tbody>\n'
                        f'          </table>\n        </div>')
        elif t == "stats":
            items = "\n".join(f'          <li><span class="figure">{E(item["value"])}</span>'
                              f'<span class="insight-stat-label">{E(item["label"])}</span></li>' for item in b["items"])
            body.append(f'        <ul class="insight-stats" role="list">\n{items}\n        </ul>')
        elif t == "steps":
            items = "\n".join(f'          <li><h3>{E(item["title"])}</h3><p>{E(item["text"])}</p></li>'
                              for item in b["items"])
            body.append(f'        <ol class="insight-steps">\n{items}\n        </ol>')
        elif t == "callout":
            body.append(f'        <div class="insight-callout"><p>{inline(b["content"])}</p></div>')
    if faq_shown(a):
        toc.append(("common-questions", "Common questions"))
        qs = "\n".join(f"          <h3>{E(f['q'])}</h3>\n          <p>{E(f['a'])}</p>" for f in a["faq"])
        body.append(f'        <section class="insight-faq" aria-labelledby="common-questions">\n'
                    f'          <h2 id="common-questions">Common questions</h2>\n{qs}\n        </section>')
    if a.get("sources_line"):
        body.append(f'        <p class="footnote insight-sources">{E(a["sources_line"])}</p>')

    toc_html = ""
    if toc:
        links = "\n".join(f'          <li><a href="#{hid}">{E(text)}</a></li>' for hid, text in toc)
        toc_html = f"""
        <nav class="insight-toc" aria-labelledby="toc-label">
          <p class="insight-toc-label" id="toc-label">On this page</p>
          <ul>
{links}
          </ul>
        </nav>"""
    card_html = ""
    if a.get("card"):
        c = a["card"]
        card_html = (f'\n        <figure class="insight-card"><img src="{root}assets/insights/{a["slug"]}/{E(c["file"])}" '
                     f'alt="{E(c["alt"])}" width="{c["width"]}" height="{c["height"]}" loading="lazy"></figure>')
    if a.get("card") and a["card"].get("placement") == "body":
        image_url = f'{root}assets/insights/{a["slug"]}/{E(c["file"])}'
        infographic = (f'<figure class="insight-infographic"><a href="{image_url}" target="_blank" rel="noopener">'
                       f'<img src="{image_url}" alt="{E(c["alt"])}" width="{c["width"]}" height="{c["height"]}" loading="lazy"></a>'
                       f'<figcaption>Article infographic. <a href="{image_url}" download>Download image</a></figcaption></figure>')
        first_section = next((i for i, part in enumerate(body) if re.match(r"\s*<h2\b", part)), min(1, len(body)))
        body.insert(first_section, infographic)
        card_html = ""
    byline = E(a["author"]) + (f", {E(a['author_title'])}" if a.get("author_title") else "")

    og_size = (a["card"]["width"], a["card"]["height"]) if a.get("card") else (1200, 630)
    page = head(a["seo_title"], a["description"], url, depth, ld, og_image=image, og_type="article",
                extra_meta=[("content-hash", a["content_hash"])], og_image_size=og_size)
    page += header(depth, build_stories.STORIES)
    page += f"""
<main id="top">
<article class="section" data-insight-src="insights:{a['slug']}">
  <div class="wrap">
    <p class="eyebrow crumbs"><a href="{root}insights/">Insights</a> / {E(short)}</p>
    <h1>{E(a['title'])}</h1>
    <p class="section-sub">{E(a['description'])}</p>
    <p class="insight-meta"><time datetime="{a['date_published']}">{long_date(a['date_published'])}</time><span aria-hidden="true"> · </span>{a['reading_minutes']} min read<span aria-hidden="true"> · </span>By {byline}</p>
    <hr class="rule">
    <div class="insight-grid">
      <aside class="insight-aside">{toc_html}{card_html}
      </aside>
      <div class="story-body insight-body">
{chr(10).join(body)}
      </div>
    </div>
    <hr class="rule">
{cta(depth, DEFAULT_CTA)}  </div>
</article>
</main>
"""
    page += footer(depth)
    out = OUT / a["slug"] / "index.html"
    safe_path(out.parent).mkdir(parents=True, exist_ok=True)
    safe_path(out).write_text(page, encoding="utf-8")
    return out


def insight_card(a, root):
    return f"""      <a class="card story-card insight-index-card" href="{root}insights/{a['slug']}/">
        <p class="case-label"><time datetime="{a['date_published']}">{long_date(a['date_published'])}</time></p>
        <h3>{E(a['title'])}</h3>
        <p class="insight-excerpt">{E(a['excerpt'])}</p>
        <span class="story-read">Read the guide</span>
      </a>"""


def build_index(articles):
    depth = 1
    root = "../" * depth
    url = f"{SITE}/insights/"
    coll = {"@context": "https://schema.org", "@type": "CollectionPage", "name": "Insights", "url": url,
            "description": INDEX_DESCRIPTION, "inLanguage": "en", "publisher": org(),
            "mainEntity": {"@type": "ItemList", "itemListElement": [
                {"@type": "ListItem", "position": i, "url": article_url(a), "name": a["title"]}
                for i, a in enumerate(articles, 1)]}}
    cards = "\n".join(insight_card(a, root) for a in articles)
    page = head("Insights | BOM Bridge Group", INDEX_DESCRIPTION, url, depth, [coll], og_type="website")
    page += header(depth, build_stories.STORIES)
    page += f"""
<main id="top">
<section class="section">
  <div class="wrap">
    <p class="eyebrow">Insights</p>
    <h1>Insights</h1>
    <p class="section-sub">{E(INDEX_SUB)}</p>
    <hr class="rule">
    <div class="story-cards">
{cards}
    </div>
    <hr class="rule">
{cta(depth)}  </div>
</section>
</main>
"""
    page += footer(depth)
    out = OUT / "index.html"
    safe_path(out.parent).mkdir(parents=True, exist_ok=True)
    safe_path(out).write_text(page, encoding="utf-8")
    return out


def build_sitemap(articles):
    urls = [(f"{SITE}/insights/", max(a["date_modified"] for a in articles))] + [
        (article_url(a), a["date_modified"]) for a in articles]
    body = "\n".join(f"  <url><loc>{u}</loc><lastmod>{d}</lastmod></url>" for u, d in urls)
    safe_path(OUT / "sitemap.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{body}\n</urlset>\n',
        encoding="utf-8")


def take_down(articles):
    """Remove pages and card folders of articles whose data file is gone; with none left, the whole insights/ folder."""
    keep = {a["slug"] for a in articles}
    removed = []
    for base in (OUT, ASSETS):
        if not safe_path(base).is_dir():
            continue
        for d in sorted(p for p in base.iterdir() if p.is_dir() and p.name not in keep):
            shutil.rmtree(safe_path(d))
            removed.append(d)
    if not articles:
        for f in (OUT / "index.html", OUT / "sitemap.xml"):
            if safe_path(f).exists():
                f.unlink()
                removed.append(f)
        for base in (OUT, ASSETS):
            if safe_path(base).is_dir() and not any(base.iterdir()):
                base.rmdir()
    return removed


def set_home_menu(on):
    """Fill or empty the marked region in the hand-edited index.html."""
    path = safe_path(ROOT / "index.html")
    text = path.read_text(encoding="utf-8")
    pattern = re.compile(r"<!-- insights-nav -->.*?<!-- /insights-nav -->", re.S)
    if len(pattern.findall(text)) != 1:
        sys.exit("index.html: expected exactly one <!-- insights-nav --><!-- /insights-nav --> region")
    link = '<a class="nav-insights" href="insights/">Insights</a>' if on else ""
    new = pattern.sub(lambda m: f"<!-- insights-nav -->{link}<!-- /insights-nav -->", text)
    if new != text:
        path.write_text(new, encoding="utf-8")


def write_llms(articles):
    """llms.txt, from text already on the site only (index.html, the stories, the articles' own fields)."""
    lines = [
        "# BOM Bridge Group",
        "",
        "> BOM Bridge Group helps hardware founders benchmark, negotiate and verify manufacturing in China; a 48-hour "
        "zero-risk cost and lead-time benchmark, success-fee pricing, on-the-ground factory verification.",
        "",
        "Contact: pedro@bombridgegroup.com",
        "",
        "## Home page",
        "",
        f"- [The problem]({SITE}/#problem): You are likely running into one of these problems",
        f"- [How we work]({SITE}/#how): We help you find and make the best deal in China",
        f"- [The team]({SITE}/#team): The team behind the service",
        f"- [Network & expansion]({SITE}/#network): Our network in China and our outreach",
        f"- [Served clients]({SITE}/#clients): The clients our China team already serves",
        f"- [Success stories]({SITE}/#case): Hardware we have helped make in China",
        f"- [Connect with us]({SITE}/#connect): A 48-hour zero-risk cost & lead-time benchmark",
        "",
        "## Success stories",
        "",
        f"- [All success stories]({SITE}/success-stories/)",
    ]
    for s in build_stories.STORIES:
        lines.append(f"- [{s['title']}]({SITE}/success-stories/{s['slug']}/): {s['client']} · {s['product']}")
    if articles:
        lines += ["", "## Insights", "", f"- [Insights]({SITE}/insights/): {INDEX_SUB}"]
        for a in articles:
            lines.append(f"- [{a['title']}]({article_url(a)}): {a['description']}")
    safe_path(ROOT / "llms.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


# Everything this script (and build_stories.py, which it runs) writes or deletes. None of these, no folder above
# them and nothing inside them may be a symbolic link or junction: the build stops before writing anything.
OUTPUTS = (DATA, OUT, ASSETS, ROOT / "success-stories", ROOT / "index.html", ROOT / "robots.txt", ROOT / "llms.txt",
           ROOT / "sitemap.xml")


def main():
    refuse_links(OUTPUTS)
    articles = load_articles()  # stops here, writing nothing, when a data file is invalid
    build_stories.build_all()  # the stories' menu shows or hides the Insights link
    for d in take_down(articles):
        print("removed", d.relative_to(ROOT))
    for a in articles:
        print("wrote", build_article(a).relative_to(ROOT))
    if articles:
        print("wrote", build_index(articles).relative_to(ROOT))
        build_sitemap(articles)
        print("wrote insights/sitemap.xml")
    set_home_menu(bool(articles))
    write_robots()
    write_llms(articles)
    print(f"wrote index.html menu, robots.txt, llms.txt ({len(articles)} article{'s' if len(articles) != 1 else ''})")


if __name__ == "__main__":
    main()
