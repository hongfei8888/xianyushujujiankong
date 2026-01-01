# 闲鱼对标雷达（本地版）

面向最多 10 家闲鱼店铺，监控店铺总销量并生成本地日报的自动化脚手架。当前版本仅启动 Chromium 浏览器，后续可按需扩展抓取与报表逻辑。

## 环境要求
- Python 3.11
- pip / venv 可用
- Playwright 依赖的浏览器（通过 `python -m playwright install chromium` 安装）

## 快速开始
1) 克隆或进入项目目录后创建虚拟环境：
   ```bash
   python -m venv .venv
   .\.venv\Scripts\activate   # Windows
   # source .venv/bin/activate # macOS/Linux
   ```
2) 安装依赖：
   ```bash
   pip install -r requirements.txt
   python -m playwright install chromium
   ```
3) 配置店铺信息（最多 10 家），修改 `config.yaml`：
   - `shops` 数组中填入每个店铺的 `name` 与 `url`
   - 可按需调整 `playwright.headless` 及超时
4) 首次试跑（仅打开浏览器）：
   ```bash
   python main.py
   ```
   浏览器启动后按提示回车可关闭。

## 目录结构（固定）
```
.
├── config.yaml          # 配置文件（店铺列表、浏览器设置等）
├── data/                # SQLite 数据库存放目录
├── logs/                # 运行日志（预留）
├── main.py              # 入口脚本：启动 Playwright
├── README.md
├── reports/             # 日报输出目录
└── requirements.txt
```

## 首次运行登录说明
- 建议第一次运行时将 `browser.headless` 设为 `false`，便于在弹出的 Chromium 中手动登录闲鱼。
- 登录完成后不要清理浏览器数据，`browser.user_data_dir` 会持久化登录态，后续运行无需重复登录，可根据需要再切换为无头模式。
- 运行方式：Windows 可直接双击 `run.bat`，或在命令行执行 `.\.venv\Scripts\python.exe main.py`。

## 配置说明（摘录）
- `database.path`：SQLite 文件存放位置。
- `reports.output_dir`：日报输出目录。
- `playwright.headless`：是否无头模式。
- `shops`：店铺列表，长度不得超过 10。

## 后续扩展建议
- 在 `main.py` 中添加店铺总销量抓取逻辑并落库到 `data/xianyu_radar.db`。
- 生成日报到 `reports/`（可用 CSV/Markdown/HTML）。
- 增加日志记录与异常重试。
