#!/usr/bin/env python3
"""
仿写分析工具 (C)
===============
对已抓取的微信公众号文章进行深度分析，生成仿写模板。

流程:
  1. 读取 wechat_scraper.py 的输出 JSON
  2. 对每篇有真实链接的文章尝试抓取全文
  3. 分析标题结构、开篇钩子、段落节奏
  4. 生成可直接套用的仿写模板
  5. 导出为 Markdown 分析报告

用法:
  python3 scripts/analyze_rewrite.py \\
    --input ../output/wechat_教练对话_20260710_*.json \\
    --output ../output/rewrite_analysis.md \\
    --fetch-body

依赖:
  pip install requests beautifulsoup4
"""

import requests
import re
import json
import os
import sys
import time
import random
from datetime import datetime
from bs4 import BeautifulSoup
from urllib.parse import urlparse


# ═══════════════════════════════════════════
#  配置
# ═══════════════════════════════════════════

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}


# ═══════════════════════════════════════════
#  核心分析函数
# ═══════════════════════════════════════════

def analyze_articles(input_path, output_path, fetch_body=True, delay=1.0):
    """读取 JSON → 分析 → 输出 Markdown 报告"""
    # 1. 读取数据
    with open(input_path, "r", encoding="utf-8") as f:
        articles = json.load(f)

    print(f"[读取] {len(articles)} 篇文章", file=sys.stderr)

    session = requests.Session()
    session.headers.update(HEADERS)

    # 2. 逐篇分析
    analyses = []
    for i, art in enumerate(articles):
        print(f"[分析] {i+1}/{len(articles)} {art.get('title','')[:30]}...", file=sys.stderr)
        analysis = analyze_single(art, session, fetch_body)
        analyses.append(analysis)
        if i < len(articles) - 1 and fetch_body:
            time.sleep(delay)

    # 3. 输出报告
    report = generate_report(analyses)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(report)
    print(f"[完成] 报告 → {output_path}", file=sys.stderr)
    return analyses


def analyze_single(art, session, fetch_body=True):
    """分析单篇文章"""
    title = art.get("title", "")
    summary = art.get("summary", "")
    account = art.get("account", "")
    date = art.get("date", "")
    real_url = art.get("real_url", "")
    link = art.get("link", "")

    analysis = {
        "title": title,
        "account": account,
        "date": date,
        "real_url": real_url,
        "title_analysis": analyze_title(title),
    }

    # 尝试抓取全文
    body = ""
    if fetch_body and real_url and "mp.weixin.qq.com" in real_url:
        body = fetch_article_body(real_url, session)
        time.sleep(random.uniform(0.5, 1.5))

    if body:
        analysis["has_body"] = True
        analysis["body_length"] = len(body)
        analysis["body_analysis"] = analyze_body(body)
        analysis["rewrite_template"] = generate_template(title, body, summary, account)
    else:
        analysis["has_body"] = False
        analysis["body_length"] = 0
        analysis["rewrite_template"] = generate_template_from_summary(
            title, summary, account
        )

    return analysis


def analyze_title(title):
    """深度分析标题"""
    length = len(title)

    # 标点使用
    punct = {}
    for p in ["?", "？", "!", "！", ":", "：", "|", "丨", "——", "—", "·", "、", "，", ",", ".", "。"]:
        if p in title:
            punct[p] = title.count(p)

    # 数字
    numbers = re.findall(r"\d+", title)

    # 关键词
    keywords = extract_keywords(title)

    # 标题风格
    style_tags = []
    if "?" in title or "？" in title:
        style_tags.append("提问式")
    if "|" in title or "丨" in title:
        style_tags.append("分隔式")
    if "：" in title or ":" in title:
        style_tags.append("冒号式")
    if "——" in title or "—" in title:
        style_tags.append("破折号式")
    if numbers:
        style_tags.append("数字式")
    if length <= 12:
        style_tags.append("短标题/精炼")
    elif length >= 35:
        style_tags.append("长标题/信息密集")
    else:
        style_tags.append("适中")
    if "怎么" in title or "如何" in title or "怎样" in title or "How" in title.lower():
        style_tags.append("教程式")
    if "?" in title or "？" in title:
        style_tags.append("引发好奇心")

    return {
        "length": length,
        "punctuation": punct,
        "numbers": numbers,
        "keywords": keywords[:10],
        "style": " + ".join(style_tags) if style_tags else "陈述式",
    }


def extract_keywords(text):
    """提取关键词（基于长度和词频的启发式方法）"""
    # 先分词（简单按标点/空格切分）
    segments = re.split(r"[，。！？、；：\"'“”‘’（）、|\s…—·\[\]{}]", text)
    # 滤掉太短的
    words = [s.strip() for s in segments if len(s.strip()) >= 2]
    # 去重保序
    seen = set()
    result = []
    for w in words:
        if w not in seen:
            seen.add(w)
            result.append(w)
    return result


def analyze_body(body):
    """分析文章正文结构"""
    # 清理
    body = body.strip()
    if not body:
        return {"error": "正文为空"}

    # 分段
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", body) if len(p.strip()) > 10]

    # 总字数
    total_chars = len(body.replace(" ", "").replace("\n", ""))
    total_paras = len(paragraphs)

    # 段落长度分布
    para_lengths = [len(p) for p in paragraphs]
    avg_para_len = round(sum(para_lengths) / max(total_paras, 1), 1)
    max_para_len = max(para_lengths) if para_lengths else 0
    min_para_len = min(para_lengths) if para_lengths else 0

    # 开篇分析
    opening = ""
    opening_style = ""
    if paragraphs:
        opening = paragraphs[0][:300]
        # 判断开篇风格
        if re.search(r"^(昨天|前天|今天|刚才|最近|前两天|记得)", opening):
            opening_style = "时间引入式"
        elif re.search(r"[？?]", opening[:100]):
            opening_style = "问题引入式"
        elif re.search(r"^(我|我们|你|您|一个|有位)", opening):
            opening_style = "人物/视角引入式"
        elif re.search(r"^(如果|假设|假如|设想)", opening):
            opening_style = "假设情境式"
        elif re.search(r"^[「\"'“]", opening[:50]):
            opening_style = "金句/引用式"
        elif re.search(r"[!！]", opening[:100]):
            opening_style = "感叹/断言式"
        else:
            opening_style = "陈述引入式"

    # 收尾分析
    closing = ""
    closing_style = ""
    if len(paragraphs) >= 2:
        closing = paragraphs[-1][:200]
        if re.search(r"(关注|点赞|在看|转发|分享|收藏)", closing):
            closing_style = "号召关注式"
        elif re.search(r"(你觉得|你怎么看|你的想法|留言|评论|说说)", closing):
            closing_style = "互动式"
        elif re.search(r"(总结|综上|一句话|核心|归根结底)", closing):
            closing_style = "总结式"
        elif re.search(r"[!！]", closing):
            closing_style = "情绪收尾式"
        elif re.search(r"(愿你|希望|相信|一定会|可以做到)", closing):
            closing_style = "鼓舞式"
        else:
            closing_style = "平实收尾"

    # 句子长度分析（粗略）
    sentences = re.split(r"[。！？!?\n]", body)
    sentences = [s.strip() for s in sentences if len(s.strip()) > 5]
    sentence_lengths = [len(s) for s in sentences]
    avg_sentence_len = round(sum(sentence_lengths) / max(len(sentences), 1), 1)

    # 情绪词检测
    emotion_words = {
        "积极": ["成长", "改变", "突破", "收获", "希望", "力量", "勇气", "信心", "爱", "温暖"],
        "消极": ["痛苦", "焦虑", "恐惧", "压力", "迷茫", "无助", "困境", "失败", "挫折"],
    }
    emotion_count = {"积极": 0, "消极": 0}
    for emo_type, words in emotion_words.items():
        count = sum(body.count(w) for w in words)
        emotion_count[emo_type] = count

    return {
        "total_chars": total_chars,
        "total_paragraphs": total_paras,
        "avg_para_length": avg_para_len,
        "min_para_length": min_para_len,
        "max_para_length": max_para_len,
        "avg_sentence_length": avg_sentence_len,
        "opening": opening,
        "opening_style": opening_style,
        "closing": closing,
        "closing_style": closing_style,
        "emotion_count": emotion_count,
        "estimated_read_time_min": round(total_chars / 500, 1),
    }


def generate_template(title, body, summary, account):
    """基于全文生成仿写模板"""
    # 提取可复用的句式
    reusable_patterns = extract_reusable_patterns(body)

    body_analysis = analyze_body(body)

    return {
        "title_pattern": _title_pattern_hint(title),
        "opening_style": body_analysis.get("opening_style", ""),
        "closing_style": body_analysis.get("closing_style", ""),
        "recommended_structure": [
            f"开篇（{body_analysis.get('opening_style', '?')}，约150-300字）",
            "核心论点1 + 案例（300-500字）",
            "核心论点2 + 案例（300-500字）",
            "核心论点3 + 案例/数据（300-500字）",
            f"收尾（{body_analysis.get('closing_style', '?')}，约100-200字）",
        ],
        "reusable_patterns": reusable_patterns[:5],
        "rewrite_tips": [
            "保留原标题的「信息密度」和「情绪张力」",
            f"原文使用「{body_analysis.get('opening_style', '?')}」开篇，仿写时替换为你的场景",
            '核心论点保持「论点+案例+数据」的结构',
            "收尾保留行动号召或情感共鸣",
        ],
    }


def generate_template_from_summary(title, summary, account):
    """基于标题和摘要生成仿写模板（无法获取全文时）"""
    return {
        "title_pattern": _title_pattern_hint(title),
        "opening_style": "未知（需获取全文分析）",
        "closing_style": "未知（需获取全文分析）",
        "recommended_structure": [
            "开篇：用具体场景/问题引入（200-300字）",
            "正文：2-3个核心论点 + 案例（每段300-500字）",
            "收尾：总结 + 行动号召 / 金句（100-200字）",
        ],
        "reusable_patterns": [],
        "rewrite_tips": [
            f"标题风格：{_title_pattern_hint(title)}",
            f"摘要暗示内容方向：{summary[:60]}...",
            "建议获取全文后再深入分析结构",
        ],
    }


def _title_pattern_hint(title):
    """给出标题模式建议"""
    patterns = []
    if "|" in title or "丨" in title:
        parts = [p.strip() for p in re.split(r"[|丨]", title)]
        patterns.append(f"「{parts[0]}」为品牌/主线，「{parts[1] if len(parts)>1 else ''}」为副标题")
    if ":" in title or "：" in title:
        parts = [p.strip() for p in re.split(r"[:：]", title)]
        patterns.append(f"冒号前为场景/问题，冒号后为解答/价值")
    if "?" in title or "？" in title:
        patterns.append("提问式标题，激发读者好奇心")
    if any(c.isdigit() for c in title):
        patterns.append("含数字，增加具体感和可信度")
    if len(title) <= 12:
        patterns.append("短标题，精炼有力")
    return patterns[0] if patterns else "陈述式标题，直击核心"


def extract_reusable_patterns(body):
    """提取正文中的可复用句式模式"""
    patterns = []
    # 按句号/问号/感叹号切分句子
    sentences = re.split(r"[。！？!?\n]", body)
    for s in sentences:
        s = s.strip()
        if len(s) < 10 or len(s) > 200:
            continue
        # 检测句式模式
        pattern = None
        if re.match(r"^(如果|假如|假设)", s):
            pattern = "假设句式: " + s[:60]
        elif re.match(r"^你有没有", s):
            pattern = "问句式: " + s[:60]
        elif re.match(r"^我(们)?(都)?知道", s):
            pattern = "共识引入: " + s[:60]
        elif "不是...而是" in s or "不是" in s[:20]:
            pattern = "否定+肯定: " + s[:60]
        elif re.match(r"^真正(的|地)", s):
            pattern = "强调句式: " + s[:60]
        elif re.match(r"^(记得|记住|请记住)", s):
            pattern = "号召句式: " + s[:60]
        elif "其实" in s[:20]:
            pattern = "反转句式: " + s[:60]

        if pattern and pattern not in patterns:
            patterns.append(pattern)
            if len(patterns) >= 8:
                break
    return patterns


def fetch_article_body(real_url, session):
    """抓取微信公众号文章正文"""
    try:
        resp = session.get(real_url, timeout=15)
        resp.encoding = "utf-8"
        soup = BeautifulSoup(resp.text, "lxml")

        # 正文容器
        content = soup.select_one("#js_content") or soup.select_one(".rich_media_content")
        if content:
            for tag in content.select("script, style, svg, iframe"):
                tag.decompose()
            text = content.get_text(separator="\n", strip=True)
            if len(text) > 50:
                return text

        # 备用: rich_media_area_primary
        area = soup.select_one(".rich_media_area_primary")
        if area:
            for tag in area.select("script, style"):
                tag.decompose()
            text = area.get_text(separator="\n", strip=True)
            if len(text) > 50:
                return text

        return ""
    except Exception as e:
        print(f"    [警告] 抓取全文失败: {e}", file=sys.stderr)
        return ""


# ═══════════════════════════════════════════
#  报告生成
# ═══════════════════════════════════════════

def generate_report(analyses):
    """生成完整的 Markdown 分析报告"""
    lines = []
    lines.append(f"# 📝 仿写分析报告")
    lines.append(f"\n- 生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    lines.append(f"- 分析篇数: {len(analyses)}")
    lines.append(f"- 含全文分析: {sum(1 for a in analyses if a.get('has_body'))} 篇")
    lines.append("")
    lines.append("---\n")

    for i, a in enumerate(analyses, 1):
        lines.append(f"## {i}. {a['title']}")
        lines.append("")

        # 基本信息
        lines.append("### 基本信息")
        if a.get("account"):
            lines.append(f"- **公众号**: {a['account']}")
        if a.get("date"):
            lines.append(f"- **日期**: {a['date']}")
        if a.get("real_url"):
            lines.append(f"- **原文**: [链接]({a['real_url']})")
        lines.append(f"- **全文状态**: {'✅ 已获取' if a.get('has_body') else '❌ 仅摘要'}")

        # 标题分析
        ta = a.get("title_analysis", {})
        lines.append("\n### 标题分析")
        lines.append(f"- **长度**: {ta.get('length', 0)} 字")
        lines.append(f"- **风格**: {ta.get('style', '?')}")
        if ta.get("punctuation"):
            lines.append(f"- **标点**: {ta['punctuation']}")
        if ta.get("keywords"):
            lines.append(f"- **关键词**: {' | '.join(ta['keywords'][:6])}")
        lines.append(f"- **仿写建议**: {a.get('rewrite_template', {}).get('title_pattern', '')}")

        # 正文分析
        ba = a.get("body_analysis", {})
        lines.append(f"\n### 正文分析")
        if a.get("has_body"):
            lines.append(f"- **总字数**: {ba.get('total_chars', 0)}")
            lines.append(f"- **段落数**: {ba.get('total_paragraphs', 0)}")
            lines.append(f"- **平均段落长**: {ba.get('avg_para_length', 0)} 字")
            lines.append(f"- **平均句长**: {ba.get('avg_sentence_length', 0)} 字")
            lines.append(f"- **预计阅读时间**: {ba.get('estimated_read_time_min', 0)} 分钟")
            if ba.get("opening_style"):
                lines.append(f"- **开篇风格**: {ba['opening_style']}")
            if ba.get("closing_style"):
                lines.append(f"- **收尾风格**: {ba['closing_style']}")
            lines.append(f"- **情绪倾向**: 积极{ba.get('emotion_count',{}).get('积极',0)}词 · "
                         f"消极{ba.get('emotion_count',{}).get('消极',0)}词")

            # 开篇片段
            if ba.get("opening"):
                lines.append(f"\n> 📌 **开篇示例**\n> {ba['opening']}")
        else:
            lines.append("- 需获取全文后分析")
            if a.get("summary"):
                lines.append(f"\n> 📌 **摘要**\n> {a['summary']}")

        # 仿写模板
        rt = a.get("rewrite_template", {})
        lines.append(f"\n### ✍️ 仿写模板")

        # 推荐结构
        structure = rt.get("recommended_structure", [])
        if structure:
            lines.append("\n**推荐结构:**")
            for step in structure:
                lines.append(f"1. {step}")

        # 可复用句式
        patterns = rt.get("reusable_patterns", [])
        if patterns:
            lines.append("\n**可复用句式:**")
            for p in patterns:
                lines.append(f"- `{p}`")

        # 仿写提示
        tips = rt.get("rewrite_tips", [])
        if tips:
            lines.append("\n**💡 仿写提醒:**")
            for t in tips:
                lines.append(f"- {t}")

        lines.append("\n---\n")

    return "\n".join(lines)


# ═══════════════════════════════════════════
#  CLI
# ═══════════════════════════════════════════

def main():
    import argparse
    parser = argparse.ArgumentParser(description="仿写分析工具 (C)")
    parser.add_argument("--input", "-i", required=True, help="wechat_scraper JSON 输出路径")
    parser.add_argument("--output", "-o", default="",
                        help="输出路径（默认同目录 + _rewrite.md）")
    parser.add_argument("--no-body", action="store_true",
                        help="不抓取全文，仅基于标题+摘要分析")
    parser.add_argument("--delay", type=float, default=1.5,
                        help="全文抓取间隔秒数")
    args = parser.parse_args()

    input_path = args.input
    output_path = args.output

    if not output_path:
        base = os.path.splitext(input_path)[0]
        output_path = f"{base}_rewrite.md"

    analyze_articles(
        input_path=input_path,
        output_path=output_path,
        fetch_body=not args.no_body,
        delay=args.delay,
    )

    print(f"\n结果: {output_path}", file=sys.stderr)


if __name__ == "__main__":
    main()
