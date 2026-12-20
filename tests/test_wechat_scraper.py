"""wechat-scraper 单元测试（不发起任何网络请求）。

运行:
    python -m unittest discover -s tests -v
"""

import contextlib
import io
import subprocess
import sys
import unittest
from datetime import datetime
from pathlib import Path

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

    def test_min_reads_output_dir_and_all_formats(self):
        for fmt in ("csv", "json", "md", "all"):
            args = ws.build_parser().parse_args(
                ["-k", "个人成长", "--min-reads", "10000",
                 "--output-dir", "./out", "--format", fmt]
            )
            self.assertEqual(args.min_reads, 10000)
            self.assertEqual(args.output_dir, "./out")
            self.assertEqual(args.format, fmt)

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