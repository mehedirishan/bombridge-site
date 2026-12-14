import copy
import json
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

import build_insights
import site_common


FIXTURES = Path(__file__).resolve().parent / "fixtures"


class ParsedHTML(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.tags = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


class VisualBlocksTest(unittest.TestCase):
    def setUp(self):
        self.article = json.loads((FIXTURES / "sample-insight.json").read_text(encoding="utf-8"))
        self.table = {"type": "table", "columns": ["A", "B"], "rows": [["a", "b"]]}
        self.stats = {"type": "stats", "items": [{"value": "1", "label": "a"}] * 2}
        self.steps = {"type": "steps", "items": [{"title": "a", "text": "b"}] * 3}
        self.callout = {"type": "callout", "content": [{"text": "a"}]}

    def errors(self, *blocks):
        article = copy.deepcopy(self.article)
        article["blocks"] = list(blocks)
        return build_insights.check_article(article, article["slug"] + ".json")

    def render(self, article):
        with tempfile.TemporaryDirectory(prefix="insight-test-") as folder:
            root = Path(folder)
            with patch.object(site_common, "ROOT", root), patch.object(build_insights, "OUT", root / "insights"):
                path = build_insights.build_article(article)
                return path.read_text(encoding="utf-8")

    def test_infographic_in_article_body_and_legacy_card_in_aside(self):
        article = copy.deepcopy(self.article)
        article["card"] = {"file": "chart.png", "alt": "Data <chart>", "width": 1080, "height": 1350, "placement": "body"}
        self.assertEqual(build_insights.check_article(article, article["slug"] + ".json"), [])
        html = self.render(article)
        aside = html.split('<aside', 1)[1].split('</aside>', 1)[0]
        body = html.split('<div class="story-body insight-body">', 1)[1]
        self.assertNotIn('<img', aside)
        self.assertEqual(html.count('<figure class="insight-infographic"'), 1)
        self.assertLess(body.index('<figure'), body.index('<h2'))
        self.assertIn('alt="Data &lt;chart&gt;"', body)
        self.assertIn('width="1080" height="1350" loading="lazy"', body)
        self.assertIn(' download>Download image</a>', body)
        article["card"].pop("placement")
        legacy = self.render(article)
        self.assertIn('class="insight-card"', legacy.split('<aside', 1)[1].split('</aside>', 1)[0])
        article["card"]["placement"] = "invalid"
        self.assertTrue(build_insights.check_article(article, article["slug"] + ".json"))

    def test_existing_fixture_still_valid(self):
        self.assertEqual(build_insights.check_article(self.article, "sample-insight.json"), [])

    def test_new_blocks_at_minimum_limits(self):
        self.assertEqual(self.errors(self.table, self.stats, self.steps, self.callout), [])
        self.table["caption"] = "c"
        self.assertEqual(self.errors(self.table), [])

    def test_new_blocks_at_maximum_limits(self):
        self.table.update(caption="c" * 120, columns=["h" * 40] * 4, rows=[["c" * 160] * 4] * 8)
        self.stats["items"] = [{"value": "v" * 14, "label": "l" * 90}] * 4
        self.steps["items"] = [{"title": "t" * 60, "text": "t" * 220}] * 5
        self.callout["content"] = [{"text": "a" * 200}, {"text": "b" * 200, "href": "/#connect"}]
        self.assertEqual(self.errors(self.table, self.stats, self.steps, self.callout), [])

    def test_table_column_count(self):
        for count in (0, 1, 5):
            with self.subTest(count=count):
                self.table.update(columns=["a"] * count, rows=[["b"] * count])
                self.assertTrue(self.errors(self.table))

    def test_table_row_count(self):
        for count in (0, 9):
            with self.subTest(count=count):
                self.table["rows"] = [["a", "b"]] * count
                self.assertTrue(self.errors(self.table))

    def test_table_ragged_rows(self):
        for row in (["a"], ["a", "b", "c"]):
            with self.subTest(row=row):
                self.table["rows"] = [row]
                self.assertTrue(self.errors(self.table))

    def test_item_counts(self):
        for block, counts in ((self.stats, (0, 1, 5)), (self.steps, (0, 2, 6))):
            for count in counts:
                with self.subTest(type=block["type"], count=count):
                    invalid = copy.deepcopy(block)
                    invalid["items"] = [block["items"][0]] * count
                    self.assertTrue(self.errors(invalid))

    def test_plain_text_field_lengths_and_types(self):
        fields = (
            (self.table, ("caption",), 120),
            (self.table, ("columns", 0), 40),
            (self.table, ("rows", 0, 0), 160),
            (self.stats, ("items", 0, "value"), 14),
            (self.stats, ("items", 0, "label"), 90),
            (self.steps, ("items", 0, "title"), 60),
            (self.steps, ("items", 0, "text"), 220),
        )
        for block, path, limit in fields:
            for value in ("", " ", "x" * (limit + 1), None, True, 12, [], {}):
                with self.subTest(type=block["type"], path=path, value=value):
                    invalid = copy.deepcopy(block)
                    target = invalid
                    for key in path[:-1]:
                        target = target[key]
                    target[path[-1]] = value
                    self.assertTrue(self.errors(invalid))
            if path != ("caption",):
                invalid = copy.deepcopy(block)
                target = invalid
                for key in path[:-1]:
                    target = target[key]
                if isinstance(target, dict):
                    del target[path[-1]]
                    with self.subTest(type=block["type"], missing=path):
                        self.assertTrue(self.errors(invalid))

    def test_callout_total_text_length(self):
        for content in ([{"text": ""}], [{"text": " "}], [{"text": "a" * 200}, {"text": "b" * 201}]):
            with self.subTest(content=content):
                self.callout["content"] = content
                self.assertTrue(self.errors(self.callout))

    def test_wrong_container_types(self):
        for block, field in ((self.table, "columns"), (self.table, "rows"), (self.stats, "items"),
                             (self.steps, "items"), (self.callout, "content")):
            for value in (None, {}, "text", 3, True):
                with self.subTest(type=block["type"], field=field, value=value):
                    invalid = copy.deepcopy(block)
                    invalid[field] = value
                    self.assertTrue(self.errors(invalid))
            invalid = copy.deepcopy(block)
            del invalid[field]
            self.assertTrue(self.errors(invalid))

    def test_wrong_nested_types(self):
        for block, field in ((self.table, "rows"), (self.stats, "items"), (self.steps, "items"),
                             (self.callout, "content")):
            for value in (None, "text", 3, True, []):
                with self.subTest(type=block["type"], value=value):
                    invalid = copy.deepcopy(block)
                    invalid[field][0] = value
                    self.assertTrue(self.errors(invalid))
        for block in (None, [], "p", {}, {"type": []}, {"type": "unknown"}):
            with self.subTest(block=block):
                self.assertTrue(self.errors(block))

    def test_unknown_block_keys(self):
        for block in (self.table, self.stats, self.steps, self.callout, *self.article["blocks"]):
            with self.subTest(type=block["type"]):
                invalid = copy.deepcopy(block)
                invalid["unexpected"] = "x"
                self.assertTrue(self.errors(invalid))
        for block in (self.table, self.stats, self.steps, self.callout):
            with self.subTest(type=block["type"], key="id"):
                invalid = copy.deepcopy(block)
                invalid["id"] = "visual"
                self.assertTrue(self.errors(invalid))

    def test_unknown_nested_keys(self):
        for block, field in ((self.stats, "items"), (self.steps, "items"), (self.callout, "content")):
            with self.subTest(type=block["type"]):
                invalid = copy.deepcopy(block)
                invalid[field][0]["unexpected"] = "x"
                self.assertTrue(self.errors(invalid))
        self.assertTrue(self.errors({"type": "p", "content": [{"text": "a", "unexpected": "x"}]}))

    def test_control_characters(self):
        for control in ("\x00", "\t", "\n", "\r", "\x1f", "\x7f", "\x85", "\x9f"):
            blocks = (
                {**self.table, "caption": "a" + control},
                {**self.table, "columns": ["a" + control, "b"]},
                {**self.table, "rows": [["a" + control, "b"]]},
                {"type": "stats", "items": [{"value": "1" + control, "label": "a"}] * 2},
                {"type": "stats", "items": [{"value": "1", "label": "a" + control}] * 2},
                {"type": "steps", "items": [{"title": "a" + control, "text": "b"}] * 3},
                {"type": "steps", "items": [{"title": "a", "text": "b" + control}] * 3},
                {"type": "callout", "content": [{"text": "a" + control}]},
                {"type": "callout", "content": [{"text": "a", "href": "/" + control}]},
                {"type": "p", "content": [{"text": "a" + control}]},
            )
            for block in blocks:
                with self.subTest(control=repr(control), type=block["type"]):
                    self.assertTrue(self.errors(block))

    def test_visual_block_total(self):
        self.assertEqual(self.errors(self.callout, self.callout, self.callout, self.callout), [])
        self.assertTrue(self.errors(self.table, self.stats, self.steps, self.callout, self.callout))
        lists = [{"type": kind, "items": [[{"text": "a"}], [{"text": "b"}]]} for kind in ("ul", "ol")]
        self.assertEqual(self.errors(self.table, self.stats, self.steps, self.callout, *lists), [])

    def test_list_shape_and_item_limits(self):
        for kind in ("ul", "ol"):
            for count in (2, 8):
                with self.subTest(type=kind, count=count):
                    self.assertEqual(self.errors({"type": kind, "items": [[{"text": "a", "href": "/"}]] * count}), [])
            for count in (0, 1, 9):
                with self.subTest(type=kind, count=count):
                    self.assertTrue(self.errors({"type": kind, "items": [[{"text": "a"}]] * count}))
            self.assertTrue(self.errors({"type": kind, "items": ["a", "b"]}))
            self.assertTrue(self.errors({"type": kind, "items": [{"text": "a"}, {"text": "b"}]}))
            self.assertTrue(self.errors({"type": kind, "items": [[], []]}))

    def test_html_in_all_new_text_fields_is_escaped(self):
        text = '<b>Q7 & "A"</b>'
        self.table.update(caption=text, columns=[text, "b"], rows=[[text, "b"]])
        self.stats["items"] = [{"value": "<b>1</b>", "label": text}] * 2
        self.steps["items"] = [{"title": text, "text": text}] * 3
        self.callout["content"] = [{"text": text}]
        self.assertEqual(self.errors(self.table, self.stats, self.steps, self.callout), [])
        self.article["blocks"] = [self.table, self.stats, self.steps, self.callout]
        html = self.render(self.article)
        self.assertIn('<td>&lt;b&gt;Q7 &amp; &quot;A&quot;&lt;/b&gt;</td>', html)
        self.assertEqual(html.count("&lt;b&gt;Q7 &amp; &quot;A&quot;&lt;/b&gt;"), 12)
        self.assertNotIn("<b>", html)

    def test_callout_uses_paragraph_inline_and_link_rules(self):
        content = [{"text": "a", "href": href} for href in (
            "https://example.com/", "https://bombridgegroup.com/", "/#connect", "#section", "mailto:a@example.com",
            "javascript:alert(1)", "//example.com/", "/bad\\path", None,
        )]
        self.assertEqual(self.errors({"type": "callout", "content": content}), [])
        self.article["blocks"] = [{"type": "callout", "content": content}]
        html = self.render(self.article)
        fragment = html.split('<div class="insight-callout"><p>', 1)[1].split("</p></div>", 1)[0]
        self.assertEqual(fragment, build_insights.inline(content))
        self.assertIn('rel="noopener" target="_blank"', fragment)
        for href in ("javascript:", "//example.com/", "bad\\path"):
            self.assertNotIn('href="' + href, fragment)
        self.callout["content"] = [{"text": "a", "href": True}]
        self.assertTrue(self.errors(self.callout))

    def test_visual_fixture_markup_and_contents(self):
        article = json.loads((FIXTURES / "sample-insight-visuals.json").read_text(encoding="utf-8"))
        self.assertEqual(build_insights.check_article(article, "sample-insight-visuals.json"), [])
        self.assertEqual({b["type"] for b in article["blocks"]}, set(build_insights.BLOCK_TYPES))
        html = self.render(article)
        tags = ParsedHTML(html).tags
        for tag, classname in (("div", "insight-table"), ("ul", "insight-stats"), ("ol", "insight-steps"),
                               ("div", "insight-callout")):
            with self.subTest(classname=classname):
                self.assertTrue(any(t == tag and classname in attrs.get("class", "").split() for t, attrs in tags))
        for tag in ("table", "caption", "thead", "tbody"):
            self.assertTrue(any(t == tag for t, _ in tags))
        self.assertEqual(sum(t == "th" and attrs.get("scope") == "col" for t, attrs in tags), 3)
        toc = html.split('<nav class="insight-toc"', 1)[1].split("</nav>", 1)[0]
        self.assertEqual(toc.count("<li>"), 2)
        self.assertIn("Compare the quotes", toc)
        self.assertIn("Review before placing a sample order", toc)
        self.assertNotIn("Check the baseline", toc)
        self.assertIn("3 min read", html)

    def test_optional_caption_is_omitted(self):
        self.article["blocks"] = [self.table]
        self.assertNotIn("<caption>", self.render(self.article))

    def test_invalid_article_stops_entire_build_before_writing(self):
        with tempfile.TemporaryDirectory(prefix="insight-invalid-") as folder:
            root = Path(folder)
            data = root / "_insights"
            data.mkdir()
            valid = copy.deepcopy(self.article)
            valid["slug"] = "a-valid"
            invalid = copy.deepcopy(self.article)
            invalid["slug"] = "z-invalid"
            invalid["blocks"] = [self.callout] * 5
            for article in (valid, invalid):
                (data / (article["slug"] + ".json")).write_text(json.dumps(article), encoding="utf-8")
            sentinel = root / "existing-page.html"
            sentinel.write_bytes(b"existing page\r\n")
            before = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
            with patch.object(site_common, "ROOT", root), patch.object(build_insights, "DATA", data), \
                    patch.object(build_insights, "OUTPUTS", (data,)), \
                    patch.object(build_insights.build_stories, "build_all") as stories:
                with self.assertRaisesRegex(SystemExit, "Insights not built.*"):
                    build_insights.main()
                stories.assert_not_called()
            after = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
            self.assertEqual(after, before)


if __name__ == "__main__":
    unittest.main()
