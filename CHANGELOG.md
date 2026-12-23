# 更新日志

## 0.2.0 — 2026-12-19

### 修复
- 修复 `sort_by_hot()` 无法解析带「万」的阅读量（如 `1.2万`、`10万+`）的问题：原先 `"1.2万".replace("万", "0000")` 会得到 `"1.20000"` 而解析失败返回 0，现提取为独立的 `parse_reads()` 并正确处理小数与 `+` 后缀。
- 修复 `argparse` 只在 `if __name__ == "__main__"` 中导入、作为模块导入后调用 `main()` 会报 `NameError` 的问题。
- 修复 `analyze_rewrite.extract_keywords()` 的正则因字符串拼接丢失引号、并产生 `SyntaxWarning: invalid escape sequence '\s'` 的问题，现可正确按中文弯引号切分。

### 新增
- `--min-reads N`：只保留阅读量 ≥ N 的文章（需配合 `--resolve-url --fetch-stats`）。
- `--output-dir DIR`：指定输出目录，默认仍为脚本上级的 `output/`。
- `--timeout SECONDS`：单次 HTTP 请求超时（默认 15 秒），贯穿 `sogou_search()`、`resolve_real_urls()`、`fetch_read_stats()` 三处 `session.get`。
- `--retries N`（默认 2）与统一辅助函数 `request_get(session, url, timeout=15, retries=2, backoff=1.0)`：遇到 `requests.RequestException` 时按 `backoff × 重试次数` 秒退避重试，重试耗尽后抛出最后一次异常；三处请求统一改用该函数。
- `--version`：输出版本号（`scripts/wechat_scraper.py` 顶部 `__version__ = "0.2.0"`）并退出。
- `tests/` 单元测试（28 个用例，不发起网络请求）：覆盖版本号、命令行参数解析与超时/重试传递、阅读量解析、多关键词去重、热度排序、搜狗结果页解析、标题分析与关键词提取。
- 添加 `LICENSE`（MIT，与 README 声明一致）。

### 文档
- README：修正 clone 地址、补充新参数说明与测试命令、增加更新日志入口。
- 新增 GitHub Actions 工作流 `.github/workflows/tests.yml`：push 到 `main` 与 Pull Request 时在 Python 3.10 / 3.12 / 3.13 上运行 `python -W error::SyntaxWarning -m unittest discover -s tests -v`。
- 新增 `docs/输出格式说明.md`：按 `export_csv()` / `export_json()` / `export_markdown()` 实际实现记录输出目录与文件名规则、CSV 十列与 `utf-8-sig` 编码、JSON 字段（`keywords` 为数组）、Markdown 报告结构；README 输出文件一节加入链接。

## 0.1.0 — 2026-07-11

- 初始版本：搜狗微信多关键词搜索、原文真实链接解析、阅读量/点赞抓取、综合热度排序、CSV/JSON/Markdown 导出、仿写分析工具。