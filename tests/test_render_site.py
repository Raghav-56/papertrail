"""Tests for render_site.py: digest parsing (legacy and v0.3 formats), page
rendering, and main() end to end against temp vault/site directories."""
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import papertrail as pt
import render_site as rs

LEGACY_DIGEST = """---
created: 2026-08-22
---

# PaperTrail — 2026-08-22

## 1. Old style paper
*Ada · 2026-08-21 · score 4 (matched: mcp) · source: `arxiv`*

An abstract that
spans two lines.

https://arxiv.org/abs/2408.0100

## 2. Second <b>paper</b>
*Bob · 2026-08-21 · score 3 (matched: agent) · source: `hn`*

[link](https://example.com/hn)
"""

DAILY_ITEMS = [
    {"title": "Agent memory", "url": "https://arxiv.org/abs/2408.0200", "score": 7,
     "published": "2026-08-24", "summary": "Long-term memory for agents."},
    {"title": "KV cache tricks", "url": "https://arxiv.org/abs/2408.0201", "score": 5,
     "published": "2026-08-24", "summary": "Faster inference."},
]
POOL_ITEMS = [
    {"title": "Pool paper", "url": "https://arxiv.org/abs/2408.0300", "score": 4,
     "value": 12.5, "first_seen": "2026-08-20", "prev_rank": 3, "rank": 1},
]


def v03_digest(tmp: Path, daily, pool, day=date(2026, 8, 25)) -> str:
    out = tmp / f"{day.isoformat()}-papertrail.md"
    pt.render_markdown(daily, pool, out, day)
    return out.read_text()


class ParseTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def test_legacy_digest(self):
        entries = rs.parse(LEGACY_DIGEST)
        self.assertEqual([e["title"] for e in entries],
                         ["1. Old style paper", "2. Second <b>paper</b>"])
        self.assertEqual(entries[0]["abstract"], "An abstract that spans two lines.")
        self.assertEqual(entries[0]["link"], "https://arxiv.org/abs/2408.0100")
        self.assertTrue(entries[0]["meta"].startswith("Ada · 2026-08-21"))
        self.assertEqual(entries[1]["link"], "https://example.com/hn")

    def test_v03_digest_round_trip_excludes_pool_section(self):
        entries = rs.parse(v03_digest(self.tmp, DAILY_ITEMS, POOL_ITEMS))
        self.assertEqual([e["title"] for e in entries], ["1. Agent memory", "2. KV cache tricks"])
        self.assertEqual(entries[0]["link"], "https://arxiv.org/abs/2408.0200")
        self.assertEqual(entries[0]["meta"], "2026-08-24 · score 7")
        self.assertEqual(entries[0]["abstract"], "Long-term memory for agents.")

    def test_only_exact_section_headings_switch_sections(self):
        md = "## Monthly value pool — top 10\n- x\n## Daily feedback loops\n*m*\nabs\n"
        self.assertEqual(rs.parse(md), [])  # still inside the pool section
        md = "## Daily feedback loops\n*m*\nabs\n"
        self.assertEqual([e["title"] for e in rs.parse(md)], ["Daily feedback loops"])

    def test_v03_empty_daily_has_no_entries(self):
        self.assertEqual(rs.parse(v03_digest(self.tmp, [], POOL_ITEMS)), [])


class RenderTest(unittest.TestCase):
    def test_render_index_escapes_and_counts(self):
        page, n = rs.render_index({"date": "2026-08-24", "items": [
            {"title": "<script>x</script>", "url": "https://e.com/?a=1&b=\"2\"",
             "score": 3, "published": "2026-08-23", "summary": "s & t"}]})
        self.assertEqual(n, 1)
        self.assertNotIn("<script>x</script>", page)
        self.assertIn("&lt;script&gt;x&lt;/script&gt;", page)
        self.assertIn('href="https://e.com/?a=1&amp;b=&quot;2&quot;"', page)
        self.assertIn("2026-08-23 · SCORE 3", page)
        self.assertIn("s &amp; t", page)

    def test_rank_badge(self):
        self.assertEqual(rs._rank_badge(1, None), "")
        self.assertEqual(rs._rank_badge(2, 2), "")
        self.assertIn("▲ 5→2", rs._rank_badge(2, 5))
        self.assertIn("▼ 2→5", rs._rank_badge(5, 2))

    def test_render_pool_empty_state(self):
        page, n = rs.render_pool(None)
        self.assertEqual(n, 0)
        self.assertIn("The pool is warming up", page)
        self.assertIn("updated ?", page)

    def test_render_edition_links_neighbours(self):
        editions = [("2026-08-22", rs.parse(LEGACY_DIGEST)),
                    ("2026-08-23", [{"title": "Only", "meta": "m", "abstract": "", "link": ""}]),
                    ("2026-08-24", rs.parse(LEGACY_DIGEST))]
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "e.html"
            n = rs.render_edition(editions, 1, out)
            page = out.read_text()
        self.assertEqual(n, 1)
        self.assertIn('href="2026-08-22.html"', page)
        self.assertIn('href="2026-08-24.html"', page)
        self.assertNotIn('class="lnk"', page)  # entry without a link


class MainTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.vault, self.out = root / "vault", root / "site"
        self.vault.mkdir()

    def run_main(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = rs.main(["--vault-dir", str(self.vault), "--out-dir", str(self.out)])
        self.assertEqual(rc, 0)
        return out.getvalue(), err.getvalue()

    def test_renders_pages_archive_and_json_from_payloads(self):
        (self.vault / "2026-08-22-papertrail.md").write_text(LEGACY_DIGEST)
        v03_digest(self.vault, DAILY_ITEMS, POOL_ITEMS)
        self.out.mkdir()
        (self.out / "daily.json").write_text(json.dumps({"date": "2026-08-25", "items": DAILY_ITEMS}))
        (self.out / "pool.json").write_text(json.dumps({"generated": "2026-08-25T00:00:00Z",
                                                        "items": POOL_ITEMS}))
        stdout, stderr = self.run_main()
        self.assertEqual(stderr, "")
        self.assertIn("(2 daily) + pool.html (1 pooled) + 2 editions/archive", stdout)

        archive = (self.out / "archive.html").read_text()
        self.assertIn('<a href="2026-08-25.html">2026-08-25</a>'
                      '<span class="meta-line" style="margin:0">2 papers', archive)
        self.assertIn('<a href="2026-08-22.html">2026-08-22</a>'
                      '<span class="meta-line" style="margin:0">2 papers', archive)
        edition = (self.out / "2026-08-25.html").read_text()
        self.assertIn("Agent memory", edition)
        self.assertNotIn("Monthly value pool", edition)
        self.assertIn("▲ 3→1", (self.out / "pool.html").read_text())

        export = json.loads((self.out / "papertrail.json").read_text())
        self.assertEqual(export["schema"], 2)
        self.assertEqual([i["item_id"] for i in export["daily"]],
                         [pt.item_id(i["url"]) for i in DAILY_ITEMS])

    def test_missing_payloads_fall_back_to_latest_v03_digest(self):
        v03_digest(self.vault, DAILY_ITEMS, POOL_ITEMS)
        stdout, stderr = self.run_main()
        self.assertIn("could not load daily.json", stderr)
        self.assertIn("(2 daily) + pool.html (0 pooled)", stdout)
        index = (self.out / "index.html").read_text()
        self.assertIn("Daily Feed — 2026-08-25", index)
        self.assertIn("https://arxiv.org/abs/2408.0201", index)

    def test_malformed_payloads_render_empty_states(self):
        self.out.mkdir()
        (self.out / "daily.json").write_text("{oops")
        (self.out / "pool.json").write_text(json.dumps({"items": "nope"}))
        stdout, _ = self.run_main()
        self.assertIn("(0 daily) + pool.html (0 pooled)", stdout)
        self.assertNotIn("editions/archive", stdout)
        self.assertFalse((self.out / "archive.html").exists())
        self.assertIn("The pool is warming up", (self.out / "pool.html").read_text())


if __name__ == "__main__":
    unittest.main()
