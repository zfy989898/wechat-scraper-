# 微信公众号爆文爬虫 + 仿写分析工具

> 搜狗微信搜索驱动的自媒体内容挖掘工具，帮你发现爆款文章、分析结构、生成仿写模板。

## ✨ 功能

| 功能 | 说明 |
|------|------|
| 🔍 **多关键词搜索** | 同时搜多个关键词，自动去重聚合 |
| 📄 **原文链接解析** | 从搜狗中间页提取微信公众号真实链接 |
| 📊 **阅读量/点赞抓取** | 通过浏览器登录态获取阅读数、点赞数 |
| 🏆 **热度排序** | 按阅读量 + 新鲜度 + 标题质量综合排序 |
| ✍️ **仿写分析** | 自动分析标题风格、开篇钩子、段落结构，生成仿写模板 |
| 📁 **多格式导出** | CSV / JSON / Markdown |

## 🚀 快速开始

### 环境要求
- Python 3.8+
- pip

### 安装

```bash
# 克隆项目
git clone https://github.com/zfy989898/wechat-scraper-.git
cd wechat-scraper-

# 安装依赖
pip install -r requirements.txt
```

### 使用

```bash
# 搜索公众号文章
python scripts/wechat_scraper.py --keywords "教练对话,个人成长" --pages 3 --top 15

# 搜索 + 获取真实原文链接
python scripts/wechat_scraper.py --keywords "乳腺结节" --pages 2 --resolve-url

# 搜索 + 原文链接 + 阅读量（需要浏览器登录态）
python scripts/wechat_scraper.py --keywords "私密保养" --pages 2 --resolve-url --fetch-stats

# 仿写分析
python scripts/analyze_rewrite.py --input output/wechat_*.json --output output/analysis.md

# 只要阅读量 >= 1 万的文章，并输出到自定义目录
python scripts/wechat_scraper.py --keywords "个人成长" --pages 2 --resolve-url --fetch-stats --min-reads 10000 --output-dir ./out
```

### 获取阅读量（需要微信登录态）

微信阅读量是登录可见的。方式：
1. 打开 Chrome → 访问 `mp.weixin.qq.com` → 扫码登录
2. 保持 Chrome 开着，运行带上 `--fetch-stats` 参数即可

> 详见 `docs/获取阅读量指南.md`

## 📁 项目结构

```
wechat-scraper/
├── scripts/
│   ├── wechat_scraper.py      # 爬虫主脚本
│   └── analyze_rewrite.py     # 仿写分析脚本
├── tests/                     # 单元测试
├── output/                    # 结果输出目录
├── docs/
│   ├── 获取阅读量指南.md        # 阅读量抓取说明
│   └── 输出格式说明.md          # CSV / JSON / Markdown 字段说明
├── requirements.txt           # Python 依赖
├── CHANGELOG.md               # 更新日志
├── LICENSE                    # MIT 许可证
├── .gitignore                 # Git 忽略规则
└── README.md                  # 本文件
```

## 📖 参数说明

### wechat_scraper.py

| 参数 | 说明 | 默认 |
|------|------|------|
| `--keywords` / `-k` | 搜索关键词，逗号分隔 | **必填** |
| `--pages` / `-p` | 每关键词翻页数 | 3 |
| `--delay` | 请求间隔（自动抖动） | 2.5s |
| `--timeout` | 单次 HTTP 请求超时秒数 | 15s |
| `--retries` | 网络异常时的重试次数（最多请求 `N+1` 次） | 2 |
| `--top` | 输出前 N 条 | 20 |
| `--resolve-url` | 解析真实原文链接 | 否 |
| `--fetch-stats` | 抓取阅读量/点赞（需浏览器登录） | 否 |
| `--proxy` | HTTP 代理地址 | 无 |
| `--format` | 输出格式: csv/json/md/all | all |
| `--min-reads` | 只保留阅读量 >= N 的文章（需配合 `--resolve-url --fetch-stats`） | 0（不过滤） |
| `--output-dir` | 输出目录 | 脚本上级 `output/` |
| `--version` | 显示版本号并退出 | — |

### analyze_rewrite.py

| 参数 | 说明 | 默认 |
|------|------|------|
| `--input` / `-i` | 爬虫输出的 JSON 文件 | **必填** |
| `--output` / `-o` | 分析报告输出路径 | 自动生成 |
| `--no-body` | 不抓取全文（更快） | 否 |
| `--delay` | 抓取间隔秒数 | 1.5s |

## 📝 输出文件

- `output/wechat_关键词_时间戳.csv` — 结构化数据
- `output/wechat_关键词_时间戳.json` — 完整数据（含真实地址）
- `output/wechat_关键词_时间戳.md` — 可读报告
- `output/rewrite_*.md` — 仿写分析报告

各格式的列名、编码与字段说明见 [`docs/输出格式说明.md`](docs/输出格式说明.md)。

## 🧪 测试

```bash
python -m unittest discover -s tests -v
```

以上测试不联网。仓库也配置了 GitHub Actions（`.github/workflows/tests.yml`）：每次 push 到 `main` 或提交 Pull Request 时，会在 Python 3.10 / 3.12 / 3.13 上安装 `requirements.txt` 并运行同一套测试（附加 `-W error::SyntaxWarning`，把语法告警当作错误）。

## ⚠️ 注意事项

1. **搜狗反爬**：连续大量请求会触发验证码，建议 `--delay` ≥ 2s
2. **阅读量**：微信公众号匿名不显示阅读数，需浏览器登录态
3. **原文链接**：搜狗拼接的链接有时效性，过段时间会失效
4. **合法使用**：请遵守相关平台的使用条款，仅用于个人学习研究

## 📜 更新日志

- **0.2.0** (2026-12-19)：修复「万」后缀阅读量解析；新增 `--min-reads`、`--output-dir`、`--version`、`--timeout`、`--retries`；新增单元测试；补充 LICENSE。
- **0.1.0** (2026-07-11)：初始版本。

详见 [CHANGELOG.md](CHANGELOG.md)。

## 📄 License

MIT — 见 [LICENSE](LICENSE)。
