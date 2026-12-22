#!/usr/bin/env python3
"""
微信公众号爆文爬虫 — 增强版
===========================
功能:
  A - 原文跳转: 自动跟随搜狗链接 → 微信公众号真实原文地址
  B - 阅读量/点赞: 尝试从原文页面抓取阅读数和点赞数
  F - 多关键词: 支持 --keywords "关键词1,关键词2" 批量搜索+聚合去重
  G - 反封优化: 随机 User-Agent 池 + 可配置代理 + 智能延迟抖动
  + CSV/JSON/MD 多格式导出 + 综合热度排序

用法:
  python3 scripts/wechat_scraper.py \\
    --keywords "教练对话,生命教练,个人成长" \\
    --pages 3 --delay 2 --top 20 \\
    --resolve-url --fetch-stats \\
    --format all
"""

import argparse
import requests
import re
import csv
import json
import time
import os
import sys
import random
from datetime import datetime
from urllib.parse import quote, urljoin
from bs4 import BeautifulSoup

__version__ = "0.2.0"

# ═══════════════════════════════════════════
#  配置
# ═══════════════════════════════════════════

USER_AGENTS = [
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
]

# ═══════════════════════════════════════════
#  工具函数
# ═══════════════════════════════════════════

def make_session(proxy=None):
    """创建带随机 UA + 可选代理的 Session"""
    s = requests.Session()
    s.headers.update({
        "User-Agent": random.choice(USER_AGENTS),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Referer": "https://weixin.sogou.com/",
    })
    if proxy:
        s.proxies = {"http": proxy, "https": proxy}
    return s


def rotate_ua(session):
    """翻页/请求间轮换 UA"""
    session.headers.update({"User-Agent": random.choice(USER_AGENTS)})


def smart_delay(base, jitter=1.5):
    """base ± jitter 秒的随机延迟，下限 0.5s"""
    d = max(0.5, base + random.uniform(-jitter, jitter))
    time.sleep(d)


def request_get(session, url, timeout=15, retries=2, backoff=1.0):
    """发送 GET 请求；遇到网络异常按退避间隔重试，仍失败则抛出最后一次异常。

    retries 为首次尝试之后的重试次数（默认 2，即最多请求 3 次）。
    每次重试前等待 backoff * 已重试次数 秒（backoff=0 表示不等待）。
    """
    attempt = 0
    while True:
        try:
            return session.get(url, timeout=timeout)
        except requests.RequestException as e:
            if attempt >= retries:
                raise
            attempt += 1
            wait = backoff * attempt
            print(f"    [重试] 请求失败: {e}；{wait:.1f}s 后第 {attempt}/{retries} 次重试",
                  file=sys.stderr)
            if wait > 0:
                time.sleep(wait)


# ═══════════════════════════════════════════
#  搜狗微信搜索
# ═══════════════════════════════════════════

def sogou_search(keyword, pages=3, session=None, proxy=None, base_delay=2.0, timeout=15, retries=2):
    """在搜狗微信搜索中搜索关键词"""
    if session is None:
        session = make_session(proxy)

    articles = []
    for page in range(1, pages + 1):
        url = (
            f"https://weixin.sogou.com/weixin"
            f"?type=2&s_from=input&query={quote(keyword)}"
            f"&ie=utf8&_sug_=n&page={page}"
        )
        print(f"  [请求] 第 {page} 页 (关键词: {keyword})", file=sys.stderr)
        rotate_ua(session)

        try:
            resp = request_get(session, url, timeout=timeout, retries=retries)
            resp.encoding = "utf-8"
        except Exception as e:
            print(f"  [错误] 请求失败: {e}", file=sys.stderr)
            continue

        page_articles = _parse_sogou_page(resp.text, keyword)
        if page_articles:
            print(f"  [成功] → {len(page_articles)} 篇", file=sys.stderr)
            articles.extend(page_articles)
        else:
            print(f"  [注意] 0 篇 (可能无结果或被风控)", file=sys.stderr)
            if "请输入验证码" in resp.text or "antispider" in resp.text.lower():
                print("  [严重] 触发搜狗验证码，终止该关键词！", file=sys.stderr)
                break

        if page < pages:
            smart_delay(base_delay)

    return articles


def _parse_sogou_page(html, keyword):
    """解析搜狗搜索结果页 → 文章列表"""
    soup = BeautifulSoup(html, "lxml")
    items = soup.select('li[id^="sogou_vr_11002601_box_"]')
    articles = []

    for li in items:
        art = {}

        # 标题 + 链接
        a_tag = li.select_one('a[id^="sogou_vr_11002601_title_"]')
        if not a_tag:
            continue
        raw_url = a_tag.get("href", "")
        if raw_url.startswith("//"):
            raw_url = "https:" + raw_url
        elif raw_url.startswith("/"):
            raw_url = urljoin("https://weixin.sogou.com", raw_url)
        art["link"] = raw_url
        art["title"] = a_tag.get_text(strip=True)

        # 公众号名
        acc = li.select_one(".all-time-y2")
        art["account"] = acc.get_text(strip=True) if acc else ""

        # 摘要
        summ = li.select_one(".txt-info")
        art["summary"] = ""
        if summ:
            s = summ.get_text(strip=True)
            art["summary"] = re.sub(r"\s*\.\.\.\s*$", "", s)

        # 日期 (timeConvert('unix_ts'))
        art["date"] = ""
        script_tag = li.select_one("script")
        if script_tag:
            m = re.search(r"timeConvert\('(\d{10})'\)", script_tag.text)
            if m:
                ts = int(m.group(1))
                art["date"] = datetime.fromtimestamp(ts).strftime("%Y-%m-%d")

        # 来源关键词标记
        art["_keyword"] = keyword

        # 占位（后续填充）
        art["real_url"] = ""
        art["reads"] = ""
        art["likes"] = ""

        if art["title"] and art["link"]:
            articles.append(art)

    return articles


# ═══════════════════════════════════════════
#  A - 原文链接解析
# ═══════════════════════════════════════════

def resolve_real_urls(articles, session, delay=0.3, timeout=15, retries=2):
    """
    从搜狗链接页面的 JS 中提取微信公众号真实原文链接 (A)。
    
    搜狗中间页通过 JS 拼接字符串构造真实 URL：
      url += 'https://mp.';
      url += 'weixin.qq.c';
      url += 'om/s?src=11&...';
    我们用正则直接提取拼接，无需执行 JS 也不用过反爬。
    """
    total = len(articles)
    for i, art in enumerate(articles):
        print(f"  [A] {i+1}/{total} 解析原文链接...", file=sys.stderr)
        try:
            rotate_ua(session)
            resp = request_get(session, art["link"], timeout=timeout, retries=retries)
            resp.encoding = "utf-8"
            html = resp.text

            # 提取 url += '...' 的拼接字符串
            parts = re.findall(r"url\s*\+=\s*'([^']*)'", html)
            if parts:
                real_url = "".join(parts)
                # JS 的 replace("@","") 只替换第一个
                real_url = real_url.replace("@", "", 1)
                art["real_url"] = real_url
            else:
                art["real_url"] = ""
        except Exception as e:
            print(f"    [警告] {e}", file=sys.stderr)
            art["real_url"] = ""
        if i < total - 1:
            time.sleep(delay)
    return articles


# ═══════════════════════════════════════════
#  B - 阅读量/点赞抓取
# ═══════════════════════════════════════════

def fetch_read_stats(articles, session, delay=0.5, timeout=15, retries=2):
    """从原文页尝试抓取阅读量和点赞数"""
    total = len(articles)
    for i, art in enumerate(articles):
        url = art.get("real_url") or art["link"]
        if not url or "sogou.com" in url:
            print(f"  [B] {i+1}/{total} 无真实链接，跳过", file=sys.stderr)
            continue
        print(f"  [B] {i+1}/{total} 抓取阅读量...", file=sys.stderr)
        try:
            rotate_ua(session)
            resp = request_get(session, url, timeout=timeout, retries=retries)
            resp.encoding = "utf-8"
            html = resp.text

            # js_readNum
            m = re.search(r'<(?:span|em)[^>]*id="js_readNum"[^>]*>(.*?)</(?:span|em)>',
                          html, re.DOTALL)
            if m:
                art["reads"] = re.sub(r"<[^>]+>", "", m.group(1)).strip()

            # js_likeNum
            m = re.search(r'<(?:span|em)[^>]*id="js_likeNum"[^>]*>(.*?)</(?:span|em)>',
                          html, re.DOTALL)
            if m:
                art["likes"] = re.sub(r"<[^>]+>", "", m.group(1)).strip()

            if art["reads"] or art["likes"]:
                print(f"    ✓ 阅读:{art['reads']} 点赞:{art['likes']}", file=sys.stderr)
        except Exception as e:
            print(f"    [警告] {e}", file=sys.stderr)
        if i < total - 1:
            time.sleep(delay)
    return articles


# ═══════════════════════════════════════════
#  多关键词聚合 (F)
# ═══════════════════════════════════════════

def merge_results(all_keyword_articles):
    """多关键词结果按链接去重聚合，保留关键词列表"""
    seen = {}
    for art in all_keyword_articles:
        link = art["link"]
        if link in seen:
            # 已有 → 追加关键词
            kw_list = seen[link].get("_keywords", [seen[link].get("_keyword", "")])
            new_kw = art.get("_keyword", "")
            if new_kw and new_kw not in kw_list:
                kw_list.append(new_kw)
            seen[link]["_keywords"] = kw_list
        else:
            art["_keywords"] = [art.get("_keyword", "")]
            seen[link] = art
    return list(seen.values())


# ═══════════════════════════════════════════
#  热度排序
# ═══════════════════════════════════════════

def parse_reads(value):
    """把公众号阅读量字符串解析成整数。

    支持纯数字 ("1234")、千分位 ("1,234") 以及中文「万」后缀
    ("1.2万" -> 12000, "10万+" -> 100000)。无法解析时返回 0。
    """
    if not value:
        return 0
    s = str(value).strip().replace(",", "").replace("+", "").strip()
    if not s:
        return 0
    mult = 1
    if "万" in s:
        s = s.replace("万", "").strip()
        mult = 10000
    try:
        return int(float(s) * mult)
    except (TypeError, ValueError):
        return 0


def sort_by_hot(articles):
    """多信号综合热度排序"""
    now = datetime.now()

    def score(art):
        s = 0
        # 真实阅读量 > 1000 => 高质量爆文
        reads = parse_reads(art.get("reads", ""))
        if reads > 0:
            s += min(reads / 100, 50)  # 最多 50 分
        else:
            # 没拿到阅读量时：有摘要的加分
            if art.get("summary"):
                s += 5

        # 日期新鲜度 (越新越高, 365天封顶)
        if art.get("date"):
            try:
                d = datetime.strptime(art["date"], "%Y-%m-%d")
                days = (now - d).days
                s += max(0, 60 - days * 0.2)
            except:
                pass

        # 标题长度适中加分
        tl = len(art.get("title", ""))
        if 12 <= tl <= 40:
            s += 10
        elif tl <= 8:
            s -= 5  # 太短可能是标题党

        # 有真实原文链接加分
        if art.get("real_url") and "mp.weixin.qq.com" in art["real_url"]:
            s += 8

        return s

    return sorted(articles, key=score, reverse=True)


# ═══════════════════════════════════════════
#  导出
# ═══════════════════════════════════════════

def export_csv(articles, filepath):
    with open(filepath, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=[
            "rank", "title", "account", "date", "summary",
            "reads", "likes", "keywords", "real_url", "link"
        ])
        w.writeheader()
        for i, art in enumerate(articles, 1):
            w.writerow({
                "rank": i,
                "title": art.get("title", ""),
                "account": art.get("account", ""),
                "date": art.get("date", ""),
                "summary": art.get("summary", ""),
                "reads": art.get("reads", ""),
                "likes": art.get("likes", ""),
                "keywords": ", ".join(art.get("_keywords", [art.get("_keyword", "")])),
                "real_url": art.get("real_url", ""),
                "link": art.get("link", ""),
            })
    print(f"[导出] CSV → {filepath}", file=sys.stderr)


def export_json(articles, filepath):
    # 整理输出
    out = []
    for i, art in enumerate(articles, 1):
        out.append({
            "rank": i,
            "title": art.get("title", ""),
            "account": art.get("account", ""),
            "date": art.get("date", ""),
            "summary": art.get("summary", ""),
            "reads": art.get("reads", ""),
            "likes": art.get("likes", ""),
            "keywords": art.get("_keywords", [art.get("_keyword", "")]),
            "real_url": art.get("real_url", ""),
            "link": art.get("link", ""),
        })
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(f"[导出] JSON → {filepath}", file=sys.stderr)


def export_markdown(articles, keyword, filepath):
    """带仿写提示的 Markdown 报告"""
    lines = []
    lines.append(f"# 微信公众号爆文报告 — 「{keyword}」\n")
    lines.append(f"- 抓取时间: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    lines.append(f"- 文章总数: {len(articles)}\n")
    lines.append("---\n")

    for i, art in enumerate(articles, 1):
        lines.append(f"## {i}. {art.get('title', '无标题')}")
        if art.get("account"):
            lines.append(f"- **公众号**: {art['account']}")
        if art.get("date"):
            lines.append(f"- **日期**: {art['date']}")
        if art.get("reads"):
            lines.append(f"- **阅读量**: {art['reads']}")
        if art.get("likes"):
            lines.append(f"- **点赞**: {art['likes']}")
        if art.get("_keywords"):
            lines.append(f"- **匹配关键词**: {', '.join(art['_keywords'])}")
        if art.get("summary"):
            lines.append(f"- **摘要**: {art['summary']}")
        if art.get("real_url"):
            lines.append(f"- **原文**: [点此阅读]({art['real_url']})")
        elif art.get("link"):
            lines.append(f"- **搜狗链接**: [点此打开]({art['link']})")
        lines.append("")

        # 仿写模板占位
        lines.append("  > **💡 仿写提示**")
        lines.append("  > 1. **标题结构**: 分析其句式、标点、数字运用")
        lines.append("  > 2. **开篇钩子**: 开头的场景/问题/故事")
        lines.append("  > 3. **核心论点**: 几个主线+案例")
        lines.append("  > 4. **收尾方式**: 总结/号召/金句")
        lines.append("")

    with open(filepath, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"[导出] MD → {filepath}", file=sys.stderr)


def ensure_output_dir():
    d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "output")
    os.makedirs(d, exist_ok=True)
    return d


# ═══════════════════════════════════════════
#  CLI 入口
# ═══════════════════════════════════════════

def build_parser():
    """构造命令行参数解析器（独立函数，便于单元测试与复用）。"""
    parser = argparse.ArgumentParser(
        description="微信公众号爆文爬虫 v2 (A+B+F+G 组合增强版)"
    )
    parser.add_argument("--keywords", "-k", required=True,
                        help="搜索关键词，逗号分隔，如 '教练对话,生命教练,个人成长'")
    parser.add_argument("--pages", "-p", type=int, default=3,
                        help="每关键词翻页数 (默认 3)")
    parser.add_argument("--delay", type=float, default=2.5,
                        help="请求间隔基准秒数 (默认 2.5，会加随机抖动)")
    parser.add_argument("--timeout", type=float, default=15,
                        help="单次 HTTP 请求超时秒数 (默认 15)")
    parser.add_argument("--retries", type=int, default=2,
                        help="网络异常时的重试次数 (默认 2，即最多请求 3 次)")
    parser.add_argument("--top", type=int, default=20,
                        help="最终输出前 N 条 (默认 20)")
    parser.add_argument("--format", choices=["csv", "json", "md", "all"],
                        default="all", help="输出格式")
    parser.add_argument("--resolve-url", action="store_true",
                        help="【A】跟随跳转，解析微信公众号真实原文链接")
    parser.add_argument("--fetch-stats", action="store_true",
                        help="【B】从原文页面抓取阅读量/点赞 (需 --resolve-url)")
    parser.add_argument("--proxy", help="【G】代理地址，如 http://127.0.0.1:7890")
    parser.add_argument("--no-hot-sort", action="store_true",
                        help="关闭热度排序，按原始顺序输出")
    parser.add_argument("--min-reads", type=int, default=0,
                        help="只保留阅读量 >= N 的文章 (默认 0 不过滤；需配合 --resolve-url --fetch-stats 才能拿到阅读量)")
    parser.add_argument("--output-dir", default="",
                        help="输出目录 (默认: 脚本上级的 output/)")
    parser.add_argument("--version", action="version",
                        version=f"%(prog)s {__version__}")
    return parser


def main():
    args = build_parser().parse_args()

    keywords = [kw.strip() for kw in args.keywords.split(",") if kw.strip()]
    print(f"\n{'='*60}", file=sys.stderr)
    print(f"  微信公众号爆文搜索 v2", file=sys.stderr)
    print(f"  关键词: {keywords}", file=sys.stderr)
    print(f"  每关键词翻 {args.pages} 页 | 延迟 {args.delay}s", file=sys.stderr)
    print(f"  A(原文跳转)={'✓' if args.resolve_url else '✗'} | "
          f"B(阅读量)={'✓' if args.fetch_stats else '✗'} | "
          f"G(代理)={'✓' if args.proxy else '✗'}", file=sys.stderr)
    print(f"{'='*60}\n", file=sys.stderr)

    # 1. 多关键词搜索 (F)
    all_articles = []
    session = make_session(args.proxy)
    for kw in keywords:
        print(f"\n─── 关键词: 「{kw}」 ───", file=sys.stderr)
        arts = sogou_search(kw, pages=args.pages, session=session,
                            proxy=args.proxy, base_delay=args.delay,
                            timeout=args.timeout, retries=args.retries)
        all_articles.extend(arts)
        # 多关键词间隔
        if kw != keywords[-1]:
            smart_delay(args.delay)

    if not all_articles:
        print("\n[结果] 未找到任何文章。", file=sys.stderr)
        return

    # 2. 聚合去重 (F)
    articles = merge_results(all_articles)
    print(f"\n[聚合] 原始 {len(all_articles)} 篇 → 去重后 {len(articles)} 篇",
          file=sys.stderr)

    # 3. 原文跳转 (A)
    if args.resolve_url:
        print(f"\n─── A: 解析原文链接 ───", file=sys.stderr)
        articles = resolve_real_urls(articles, session, delay=0.3,
                                     timeout=args.timeout, retries=args.retries)

    # 4. 阅读量/点赞 (B)
    if args.fetch_stats and args.resolve_url:
        print(f"\n─── B: 抓取阅读量/点赞 ───", file=sys.stderr)
        articles = fetch_read_stats(articles, session, delay=0.3,
                                    timeout=args.timeout, retries=args.retries)

    # 4.5 阅读量下限过滤 (可选)
    if args.min_reads > 0:
        if not (args.fetch_stats and args.resolve_url):
            print("\n[警告] --min-reads 需要配合 --resolve-url --fetch-stats 才能拿到阅读量，"
                  "当前未抓取阅读量，所有文章都会被过滤。", file=sys.stderr)
        before = len(articles)
        articles = [a for a in articles
                    if parse_reads(a.get("reads", "")) >= args.min_reads]
        print(f"\n[过滤] 阅读量 >= {args.min_reads}: {before} → {len(articles)} 篇",
              file=sys.stderr)
        if not articles:
            print("\n[结果] 没有满足阅读量下限的文章。", file=sys.stderr)
            return

    # 5. 热度排序
    if not args.no_hot_sort:
        articles = sort_by_hot(articles)

    # 6. 截取 Top N
    articles = articles[:args.top]

    # 7. 输出
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    if args.output_dir:
        outdir = os.path.abspath(args.output_dir)
        os.makedirs(outdir, exist_ok=True)
    else:
        outdir = ensure_output_dir()
    safe = re.sub(r"[^\w]", "_", "_".join(keywords))[:40]

    print(f"\n{'='*60}", file=sys.stderr)
    print(f"  结果: {len(articles)} 篇爆文候选 (按热度排序)", file=sys.stderr)
    print(f"{'='*60}\n", file=sys.stderr)

    for i, art in enumerate(articles, 1):
        print(f"  #{i:2d} | {art['title']}")
        print(f"       {art.get('account','?')} | {art.get('date','?')}"
              f"{' | 📖 '+art['reads'] if art.get('reads') else ''}"
              f"{' | ❤️ '+art['likes'] if art.get('likes') else ''}")
        kw_tag = ", ".join(art.get("_keywords", [art.get("_keyword","")]))
        print(f"       [{kw_tag}] {art.get('summary','')[:60]}")
        print()

    # 导出
    prefix = os.path.join(outdir, f"wechat_{safe}_{ts}")
    if args.format in ("csv", "all"):
        export_csv(articles, f"{prefix}.csv")
    if args.format in ("json", "all"):
        export_json(articles, f"{prefix}.json")
    if args.format in ("md", "all"):
        export_markdown(articles, args.keywords, f"{prefix}.md")

    print(f"\n输出目录: {outdir}", file=sys.stderr)


if __name__ == "__main__":
    main()
