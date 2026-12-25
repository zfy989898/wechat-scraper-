"""wechat-scraper 单元测试（不发起任何网络请求）。

运行:
    python -m unittest discover -s tests -v
"""

import contextlib
import csv
import io
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import wechat_scraper as ws
import analyze_rewrite as ar


class VersionTest(unittest.TestCase):
    def test_module_version(self):
        self.assertEqual(ws.__version__, "0.2.0")

    def test_cli_version_flag(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "wechat_scraper.py"), "--version"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertIn("0.2.0", proc.stdout)


class BuildParserTest(unittest.TestCase):
    def test_defaults(self):
        args = ws.build_parser().parse_args(["-k", "教练对话"])
        self.assertEqual(args.keywords, "教练对话")
        self.assertEqual(args.pages, 3)
        self.assertEqual(args.delay, 2.5)
        self.assertEqual(args.top, 20)
        self.assertEqual(args.format, "all")
        self.assertFalse(args.resolve_url)
        self.assertFalse(args.fetch_stats)
        self.assertIsNone(args.proxy)
        self.assertFalse(args.no_hot_sort)
        self.assertEqual(args.min_reads, 0)
        self.assertEqual(args.output_dir, "")
        self.assertEqual(args.retries, 2)

    def test_min_reads_output_dir_and_all_formats(self):
        for fmt in ("csv", "json", "md", "all"):
            args = ws.build_parser().parse_args(
                ["-k", "个人成长", "--min-reads", "10000",
                 "--output-dir", "./out", "--format", fmt]
            )
            self.assertEqual(args.min_reads, 10000)
            self.assertEqual(args.output_dir, "./out")
            self.assertEqual(args.format, fmt)

    def test_timeout_default_and_custom(self):
        self.assertEqual(ws.build_parser().parse_args(["-k", "x"]).timeout, 15)
        self.assertEqual(
            ws.build_parser().parse_args(["-k", "x", "--timeout", "7.5"]).timeout,
            7.5,
        )

    def test_retries_default_and_custom(self):
        self.assertEqual(ws.build_parser().parse_args(["-k", "x"]).retries, 2)
        self.assertEqual(
            ws.build_parser().parse_args(["-k", "x", "--retries", "4"]).retries,
            4,
        )

    def test_format_rejects_unknown_choice(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                ws.build_parser().parse_args(["-k", "x", "--format", "xml"])
        self.assertEqual(ctx.exception.code, 2)

    def test_keywords_is_required(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                ws.build_parser().parse_args([])
        self.assertEqual(ctx.exception.code, 2)


class _FakeResponse:
    def __init__(self, text):
        self.text = text
        self.encoding = None


class _FakeSession:
    def __init__(self, text="<html></html>"):
        self.headers = {}
        self.timeouts = []
        self._text = text

    def get(self, url, timeout=None):
        self.timeouts.append(timeout)
        return _FakeResponse(self._text)


class TimeoutTest(unittest.TestCase):
    STATS_HTML = '<span id="js_readNum">1.2万</span><span id="js_likeNum">320</span>'

    def test_sogou_search_passes_timeout(self):
        sess = _FakeSession()
        with contextlib.redirect_stderr(io.StringIO()):
            ws.sogou_search("测试", pages=1, session=sess, timeout=7)
        self.assertEqual(sess.timeouts, [7])

    def test_resolve_real_urls_passes_timeout(self):
        sess = _FakeSession()
        arts = [{"link": "https://weixin.sogou.com/link?url=abc"}]
        with contextlib.redirect_stderr(io.StringIO()):
            ws.resolve_real_urls(arts, sess, delay=0, timeout=7)
        self.assertEqual(sess.timeouts, [7])

    def test_fetch_read_stats_passes_timeout(self):
        sess = _FakeSession(self.STATS_HTML)
        arts = [{"link": "https://weixin.sogou.com/link?url=abc",
                 "real_url": "https://mp.weixin.qq.com/s/demo"}]
        with contextlib.redirect_stderr(io.StringIO()):
            ws.fetch_read_stats(arts, sess, delay=0, timeout=7)
        self.assertEqual(sess.timeouts, [7])
        self.assertEqual(arts[0]["reads"], "1.2万")
        self.assertEqual(arts[0]["likes"], "320")

    def test_default_timeout_is_15_seconds(self):
        sess = _FakeSession()
        with contextlib.redirect_stderr(io.StringIO()):
            ws.sogou_search("测试", pages=1, session=sess)
        self.assertEqual(sess.timeouts, [15])


class _FlakySession:
    """前 failures 次 get 抛 ConnectionError，之后返回固定响应。"""

    def __init__(self, failures):
        self.headers = {}
        self.failures = failures
        self.calls = 0
        self.timeouts = []

    def get(self, url, timeout=None):
        self.calls += 1
        self.timeouts.append(timeout)
        if self.calls <= self.failures:
            raise requests.ConnectionError(f"boom {self.calls}")
        return _FakeResponse("<html></html>")


class _ErrorSession:
    def __init__(self, exc):
        self.headers = {}
        self.calls = 0
        self.exc = exc

    def get(self, url, timeout=None):
        self.calls += 1
        raise self.exc


class RetryTest(unittest.TestCase):
    def test_retries_until_success(self):
        sess = _FlakySession(failures=2)
        with contextlib.redirect_stderr(io.StringIO()), \
                mock.patch("wechat_scraper.time.sleep") as sleeper:
            resp = ws.request_get(sess, "https://example.test/x", timeout=7,
                                  retries=2, backoff=1.0)
        self.assertEqual(resp.text, "<html></html>")
        self.assertEqual(sess.calls, 3)
        self.assertEqual(sess.timeouts, [7, 7, 7])
        self.assertEqual([c.args[0] for c in sleeper.call_args_list], [1.0, 2.0])

    def test_raises_after_all_attempts_fail(self):
        sess = _ErrorSession(requests.ConnectionError("still down"))
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(requests.ConnectionError):
                ws.request_get(sess, "https://example.test/x", retries=2, backoff=0)
        self.assertEqual(sess.calls, 3)

    def test_zero_retries_makes_single_attempt(self):
        sess = _ErrorSession(requests.Timeout("slow"))
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(requests.Timeout):
                ws.request_get(sess, "https://example.test/x", retries=0, backoff=0)
        self.assertEqual(sess.calls, 1)

    def test_non_request_exceptions_are_not_retried(self):
        sess = _ErrorSession(ValueError("bad url"))
        with self.assertRaises(ValueError):
            ws.request_get(sess, "not-a-url", retries=2, backoff=0)
        self.assertEqual(sess.calls, 1)

    def test_three_call_sites_retry_through_request_get(self):
        with contextlib.redirect_stderr(io.StringIO()), \
                mock.patch("wechat_scraper.time.sleep"):
            s1 = _FlakySession(failures=2)
            ws.sogou_search("测试", pages=1, session=s1)
            self.assertEqual(s1.calls, 3)

            s2 = _FlakySession(failures=2)
            ws.resolve_real_urls([{"link": "https://weixin.sogou.com/link?url=a"}],
                                 s2, delay=0)
            self.assertEqual(s2.calls, 3)

            s3 = _FlakySession(failures=2)
            ws.fetch_read_stats(
                [{"link": "https://weixin.sogou.com/link?url=a",
                  "real_url": "https://mp.weixin.qq.com/s/demo"}], s3, delay=0)
            self.assertEqual(s3.calls, 3)


class ParseReadsTest(unittest.TestCase):
    def test_plain_number(self):
        self.assertEqual(ws.parse_reads("1234"), 1234)

    def test_thousands_separator(self):
        self.assertEqual(ws.parse_reads("1,234"), 1234)

    def test_wan_suffix(self):
        self.assertEqual(ws.parse_reads("1.2万"), 12000)

    def test_wan_plus_suffix(self):
        self.assertEqual(ws.parse_reads("10万+"), 100000)

    def test_empty_and_invalid(self):
        self.assertEqual(ws.parse_reads(""), 0)
        self.assertEqual(ws.parse_reads(None), 0)
        self.assertEqual(ws.parse_reads("not-a-number"), 0)


class MergeResultsTest(unittest.TestCase):
    def test_dedupe_and_merge_keywords(self):
        arts = [
            {"link": "https://a", "title": "A", "_keyword": "k1"},
            {"link": "https://b", "title": "B", "_keyword": "k1"},
            {"link": "https://a", "title": "A", "_keyword": "k2"},
        ]
        merged = ws.merge_results(arts)
        self.assertEqual(len(merged), 2)
        first = next(a for a in merged if a["link"] == "https://a")
        self.assertEqual(first["_keywords"], ["k1", "k2"])


class SortByHotTest(unittest.TestCase):
    def test_wan_reads_rank_higher_than_hundreds(self):
        today = datetime.now().strftime("%Y-%m-%d")
        arts = [
            {"title": "普通的标题刚好十二个字", "reads": "300", "date": today},
            {"title": "另一个普通标题刚好十二个字", "reads": "1.2万", "date": today},
        ]
        ranked = ws.sort_by_hot(arts)
        self.assertEqual(ranked[0]["reads"], "1.2万")


class ParseSogouPageTest(unittest.TestCase):
    HTML = """
    <html><body>
    <li id="sogou_vr_11002601_box_0">
      <a id="sogou_vr_11002601_title_0" href="//weixin.sogou.com/link?url=abc">测试标题</a>
      <span class="all-time-y2">测试公众号</span>
      <p class="txt-info">摘要内容...</p>
      <script>timeConvert('1751900000')</script>
    </li>
    </body></html>
    """

    def test_parse_item(self):
        arts = ws._parse_sogou_page(self.HTML, "测试")
        self.assertEqual(len(arts), 1)
        art = arts[0]
        self.assertEqual(art["title"], "测试标题")
        self.assertEqual(art["account"], "测试公众号")
        self.assertEqual(art["summary"], "摘要内容")
        self.assertEqual(art["link"], "https://weixin.sogou.com/link?url=abc")
        self.assertEqual(
            art["date"],
            datetime.fromtimestamp(1751900000).strftime("%Y-%m-%d"),
        )
        self.assertEqual(art["_keyword"], "测试")


class ExportTest(unittest.TestCase):
    ARTICLES = [
        {
            "title": "标题甲",
            "account": "公众号甲",
            "date": "2026-12-24",
            "summary": "摘要甲",
            "reads": "1.2万",
            "likes": "88",
            "_keywords": ["个人成长", "教练对话"],
            "real_url": "https://mp.weixin.qq.com/s/abc",
            "link": "https://weixin.sogou.com/link?url=abc",
        },
        {
            "title": "标题乙",
            "account": "公众号乙",
            "date": "2026-12-23",
            "summary": "",
            "reads": "300",
            "likes": "",
            "_keyword": "个人成长",
            "link": "https://weixin.sogou.com/link?url=def",
        },
    ]

    def test_export_csv_header_and_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "out.csv"
            with contextlib.redirect_stderr(io.StringIO()) as err:
                ws.export_csv(self.ARTICLES, str(path))
            self.assertIn("[导出] CSV", err.getvalue())
            raw = path.read_bytes()
            self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
            with open(path, encoding="utf-8-sig", newline="") as f:
                rows = list(csv.reader(f))
            self.assertEqual(rows[0], [
                "rank", "title", "account", "date", "summary",
                "reads", "likes", "keywords", "real_url", "link",
            ])
            self.assertEqual(len(rows), 3)
            self.assertEqual(rows[1], [
                "1", "标题甲", "公众号甲", "2026-12-24", "摘要甲",
                "1.2万", "88", "个人成长, 教练对话",
                "https://mp.weixin.qq.com/s/abc",
                "https://weixin.sogou.com/link?url=abc",
            ])
            self.assertEqual(rows[2][0], "2")
            self.assertEqual(rows[2][7], "个人成长")
            self.assertEqual(rows[2][8], "")

    def test_export_json_fields_and_ranks(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "out.json"
            with contextlib.redirect_stderr(io.StringIO()) as err:
                ws.export_json(self.ARTICLES, str(path))
            self.assertIn("[导出] JSON", err.getvalue())
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual([item["rank"] for item in data], [1, 2])
            self.assertEqual(list(data[0].keys()), [
                "rank", "title", "account", "date", "summary",
                "reads", "likes", "keywords", "real_url", "link",
            ])
            self.assertEqual(data[0]["keywords"], ["个人成长", "教练对话"])
            self.assertEqual(data[1]["keywords"], ["个人成长"])
            self.assertEqual(data[0]["real_url"], "https://mp.weixin.qq.com/s/abc")
            self.assertEqual(data[1]["real_url"], "")

    def test_export_markdown_sections_and_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "out.md"
            with contextlib.redirect_stderr(io.StringIO()) as err:
                ws.export_markdown(self.ARTICLES, "个人成长", str(path))
            self.assertIn("[导出] MD", err.getvalue())
            text = path.read_text(encoding="utf-8")
            self.assertIn("# 微信公众号爆文报告 — 「个人成长」", text)
            self.assertIn("- 文章总数: 2", text)
            self.assertIn("## 1. 标题甲", text)
            self.assertIn("- **阅读量**: 1.2万", text)
            self.assertIn("- **匹配关键词**: 个人成长, 教练对话", text)
            self.assertIn(
                "- **原文**: [点此阅读](https://mp.weixin.qq.com/s/abc)", text
            )
            self.assertIn("## 2. 标题乙", text)
            self.assertIn(
                "- **搜狗链接**: [点此打开](https://weixin.sogou.com/link?url=def)",
                text,
            )


class AnalyzeRewriteTest(unittest.TestCase):
    def test_analyze_title_flags_question_style(self):
        result = ar.analyze_title("为什么你的公众号没人看？")
        self.assertIn("提问式", result["style"])
        self.assertGreater(result["length"], 0)

    def test_extract_keywords_dedupes(self):
        kws = ar.extract_keywords("个人成长，个人成长，教练对话")
        self.assertEqual(kws, ["个人成长", "教练对话"])

    def test_extract_keywords_handles_curly_quotes(self):
        kws = ar.extract_keywords("“个人成长”，教练对话")
        self.assertEqual(kws, ["个人成长", "教练对话"])


if __name__ == "__main__":
    unittest.main()