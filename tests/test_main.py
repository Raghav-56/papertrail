"""End-to-end tests for papertrail.main() and the network fetchers, with every
network call mocked and every output path redirected into a temp directory."""
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import papertrail as pt

TODAY = date(2026, 8, 25)


def _entry(title, abstract, arxiv_id, published):
    return f"""
<entry>
  <title>{title}</title>
  <summary>{abstract}</summary>
  <id>http://arxiv.org/abs/{arxiv_id}</id>
  <published>{published}T00:00:00Z</published>
  <author><name>A. Author</name></author>
  <author><name>B. Author</name></author>
</entry>"""


ATOM = ('<?xml version="1.0" encoding="UTF-8"?>'
        '<feed xmlns="http://www.w3.org/2005/Atom">'
        + _entry("Agentic   tool use\n at scale", "mechanistic interpretability of agents",
                 "2408.1001", "2026-08-24")
        + _entry("Unrelated botany", "leaves and roots", "2408.1002", "2026-08-24")
        + _entry("Older agent paper", "memory retrieval for agents", "2408.1003", "2026-08-20")
        + "</feed>").encode()

PAPERS = pt.parse_arxiv_atom(ATOM)

HN_STORY = {"title": "Agent security and prompt injection", "abstract": "120 points",
            "link": "https://example.com/hn-story", "published": "2026-08-24", "authors": []}


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class FetchTest(unittest.TestCase):
    def test_fetch_papers_builds_query_and_parses(self):
        with mock.patch.object(pt.urllib.request, "urlopen",
                               return_value=_Resp(ATOM)) as urlopen:
            papers = pt.fetch_papers(["cs.AI", "cs.CL"], max_results=5)
        req = urlopen.call_args.args[0]
        self.assertTrue(req.full_url.startswith("https://export.arxiv.org/api/query?"))
        self.assertIn("search_query=cat%3Acs.AI+OR+cat%3Acs.CL", req.full_url)
        self.assertIn("max_results=5", req.full_url)
        self.assertEqual(req.get_header("User-agent"), "PaperTrail/0.3")
        self.assertEqual(len(papers), 3)
        self.assertEqual(papers[0]["title"], "Agentic tool use at scale")
        self.assertEqual(papers[0]["authors"], ["A. Author", "B. Author"])
        self.assertEqual(papers[0]["published"], "2026-08-24")

    def test_fetch_hn_stories_skips_untitled_and_falls_back_to_item_url(self):
        data = {"hits": [
            {"title": "Has url", "url": "https://e.com/x", "points": 50,
             "num_comments": 7, "created_at": "2026-08-24T10:00:00Z", "objectID": "1"},
            {"title": "", "url": "https://e.com/empty", "objectID": "2"},
            {"title": "Ask HN", "url": None, "points": 30, "objectID": "3",
             "created_at": "2026-08-23T01:00:00Z"},
        ]}
        with mock.patch.object(pt, "_http_json", return_value=data) as http:
            stories = pt.fetch_hn_stories(min_points=25)
        self.assertIn("points%3E25", http.call_args.args[0])
        self.assertEqual([s["title"] for s in stories], ["Has url", "Ask HN"])
        self.assertEqual(stories[0]["abstract"], "50 points, 7 comments on Hacker News")
        self.assertEqual(stories[1]["link"], "https://news.ycombinator.com/item?id=3")
        self.assertEqual(stories[1]["published"], "2026-08-23")

    def test_fetch_hn_signals_counts_titled_hits_and_best_points(self):
        data = {"hits": [{"title": "a", "points": 10}, {"title": "b", "points": None},
                         {"title": "", "points": 999}, {"title": "c", "points": 42}]}
        with mock.patch.object(pt, "_http_json", return_value=data):
            self.assertEqual(pt.fetch_hn_signals("x"), (3, 42))

    def test_fetch_hn_signals_network_error_is_zero(self):
        with mock.patch.object(pt, "_http_json", side_effect=OSError("down")):
            self.assertEqual(pt.fetch_hn_signals("x"), (0, 0))

    def test_http_json_sends_user_agent(self):
        with mock.patch.object(pt.urllib.request, "urlopen",
                               return_value=_Resp(b'{"ok": 1}')) as urlopen:
            self.assertEqual(pt._http_json("https://hn.example/api", timeout=5), {"ok": 1})
        req = urlopen.call_args.args[0]
        self.assertEqual(req.get_header("User-agent"), "PaperTrail/0.3")
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 5)


class MainTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.vault = self.root / "vault"
        self.web = self.root / "web"
        self.state = self.root / "pool_state.json"
        for target, kwargs in [
            ("load_keywords", {"return_value": dict(pt.KEYWORDS)}),
            ("load_suppressed_ids", {"return_value": set()}),
            ("fetch_hn_signals", {"return_value": (2, 150)}),
        ]:
            patcher = mock.patch.object(pt, target, **kwargs)
            self.addCleanup(patcher.stop)
            setattr(self, target, patcher.start())

    def run_main(self, *extra):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = pt.main(["--vault-dir", str(self.vault), "--web-dir", str(self.web),
                          "--pool-state", str(self.state), "--today", TODAY.isoformat(),
                          *extra])
        return rc, out.getvalue(), err.getvalue()

    def web_json(self, name):
        return json.loads((self.web / name).read_text())

    def test_arxiv_run_writes_daily_pool_state_and_digest(self):
        with mock.patch.object(pt, "fetch_papers", return_value=PAPERS), \
             mock.patch.object(pt, "fetch_hn_stories") as hn:
            rc, out, err = self.run_main()
        self.assertEqual(rc, 0)
        self.assertEqual(err, "")
        hn.assert_not_called()

        daily = self.web_json("daily.json")
        self.assertEqual(daily["date"], "2026-08-25")
        self.assertEqual([i["title"] for i in daily["items"]], ["Agentic tool use at scale"])
        self.assertEqual(daily["items"][0]["source"], "arxiv")

        pool = self.web_json("pool.json")
        self.assertTrue(pool["generated"].endswith("Z"))
        self.assertEqual({i["title"] for i in pool["items"]},
                         {"Agentic tool use at scale", "Unrelated botany", "Older agent paper"})
        self.assertEqual(json.loads(self.state.read_text())["entries"].keys(),
                         {i["item_id"] for i in pool["items"]})

        digest = (self.vault / "2026-08-25-papertrail.md").read_text()
        self.assertIn("# PaperTrail Digest — 2026-08-25", digest)
        self.assertIn("## Daily feed — 1 papers from yesterday", digest)
        self.assertIn(f"WROTE {self.vault / '2026-08-25-papertrail.md'} (daily=1, pool=3)", out)

    def test_second_run_tracks_rank_movement_from_persisted_state(self):
        with mock.patch.object(pt, "fetch_papers", return_value=PAPERS):
            self.run_main()
        # The botany paper suddenly gets HN traction on the next run.
        self.fetch_hn_signals.side_effect = (
            lambda title: (40, 5000) if "botany" in title else (0, 0))
        with mock.patch.object(pt, "fetch_papers", return_value=PAPERS):
            self.run_main("--today", "2026-08-26")
        top = self.web_json("pool.json")["items"][0]
        self.assertEqual(top["title"], "Unrelated botany")
        self.assertEqual(top["rank"], 1)
        self.assertGreater(top["prev_rank"], 1)
        digest = (self.vault / "2026-08-26-papertrail.md").read_text()
        self.assertIn("▲", digest)

    def test_empty_daily_still_writes_friendly_message(self):
        old_only = [p for p in PAPERS if p["published"] != "2026-08-24"]
        with mock.patch.object(pt, "fetch_papers", return_value=old_only):
            rc, out, _ = self.run_main()
        self.assertEqual(rc, 0)
        self.assertIn("EMPTY_DAILY", out)
        self.assertEqual(self.web_json("daily.json")["items"], [])
        digest = (self.vault / "2026-08-25-papertrail.md").read_text()
        self.assertIn("Nothing worth your time today", digest)

    def test_suppressed_items_are_dropped_from_both_feeds(self):
        self.load_suppressed_ids.return_value = {pt.item_id("http://arxiv.org/abs/2408.1001")}
        with mock.patch.object(pt, "fetch_papers", return_value=PAPERS):
            _, out, _ = self.run_main()
        self.assertIn("SUPPRESSED 1 item(s) from feeds", out)
        self.assertEqual(self.web_json("daily.json")["items"], [])
        self.assertNotIn("Agentic tool use at scale",
                         {i["title"] for i in self.web_json("pool.json")["items"]})

    def test_arxiv_down_falls_back_to_hn_for_daily_and_skips_pool(self):
        with mock.patch.object(pt, "fetch_papers", side_effect=OSError("arxiv 503")), \
             mock.patch.object(pt, "fetch_hn_stories", return_value=[HN_STORY]):
            rc, _, err = self.run_main()
        self.assertEqual(rc, 0)
        self.assertIn("FETCH_ERROR arxiv: arxiv 503", err)
        daily = self.web_json("daily.json")["items"]
        self.assertEqual([(i["title"], i["source"]) for i in daily],
                         [("Agent security and prompt injection", "hn")])
        self.assertEqual(self.web_json("pool.json")["items"], [])
        self.assertFalse(self.state.exists(), "pool state must not change without arXiv data")
        self.fetch_hn_signals.assert_not_called()

    def test_both_sources_down_writes_empty_outputs(self):
        with mock.patch.object(pt, "fetch_papers", side_effect=OSError("arxiv 503")), \
             mock.patch.object(pt, "fetch_hn_stories", side_effect=OSError("hn down")):
            rc, out, err = self.run_main()
        self.assertEqual(rc, 0)
        self.assertIn("FETCH_ERROR hn-fallback: hn down", err)
        self.assertEqual(self.web_json("daily.json")["items"], [])
        self.assertIn("(daily=0, pool=0)", out)

    def test_unwritable_pool_state_warns_but_publishes(self):
        self.state = self.root / "missing-dir" / "pool_state.json"
        with mock.patch.object(pt, "fetch_papers", return_value=PAPERS):
            rc, _, err = self.run_main()
        self.assertEqual(rc, 0)
        self.assertIn("WARNING: could not persist pool state", err)
        self.assertEqual(len(self.web_json("pool.json")["items"]), 3)

    def test_rejects_malformed_today(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            pt.main(["--today", "25-08-2026"])


if __name__ == "__main__":
    unittest.main()
