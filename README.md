# 闲鱼爆品雷达

一个功能完整的闲鱼商品数据采集与分析工具，支持自动采集商品信息、生成 Excel 报表、数据趋势分析。

## 功能特性

- ✅ **商品数据采集**：自动采集商品标题、价格、销量、想要数、浏览量、转化率等
- ✅ **店铺信息采集**：采集店铺名称、累计销量、店铺链接
- ✅ **图片下载**：可选下载商品图片到本地（默认关闭以提高速度）
- ✅ **Excel 报表**：自动生成 Excel 日报，支持数据趋势分析
- ✅ **数据持久化**：SQLite 数据库存储，支持历史数据查询
- ✅ **登录态保持**：浏览器会话持久化，无需重复登录
- ✅ **可配置调度**：支持定时自动采集（固定间隔或固定时间点）

## 环境要求

- Python 3.10+
- Windows / macOS / Linux

## 快速开始

### 1. 安装依赖

```bash
# 创建虚拟环境（推荐）
python -m venv .venv

# 激活虚拟环境
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

# 安装 Python 依赖
pip install -r requirements.txt

# 安装 Playwright 浏览器
python -m playwright install chromium
```

### 2. 配置商品链接

编辑 `配置文件夹/shops.txt`，每行一个商品链接：

```
https://www.goofish.com/item?id=xxxxx
https://www.goofish.com/item?id=yyyyy
```

### 3. 运行采集

```bash
# 方式1：直接运行
python -m 核心代码.main

# 方式2：使用批处理文件（Windows）
run.bat

# 方式3：指定关键字
python -m 核心代码.main --keyword "你的关键字"
```

### 4. 查看结果

采集完成后，查看 `闲鱼数据监控.xlsx` 文件。

## 配置说明

编辑 `配置文件夹/settings.txt`：

```ini
# ----- 浏览器配置 -----
headless=false              # 是否无头模式
timeout_ms=15000           # 页面加载超时时间(毫秒)
user_data_dir=data/chromium_profile  # 浏览器用户数据目录

# ----- 采集配置 -----
delay_min=3                # 请求间隔最小值(秒)
delay_max=8                # 请求间隔最大值(秒)
no_login_check=False       # 跳过登录确认
download_images=false      # 是否下载商品图片到本地

# ----- 自动采集调度配置 -----
scheduler_mode=disabled    # 调度模式: disabled/interval/time
scheduler_interval=6       # 采集间隔（小时）
scheduler_times=09:00,18:00  # 每天采集时间
```

## 目录结构

```
.
├── 配置文件夹/
│   ├── settings.txt       # 配置文件
│   └── shops.txt          # 商品链接列表
├── 核心代码/              # 核心代码模块
│   ├── main.py           # 主程序
│   ├── parser.py         # 数据解析
│   ├── crawler.py        # 浏览器控制
│   ├── db.py             # 数据库操作
│   ├── excel_writer.py   # Excel 报表生成
│   └── ...
├── data/                  # 数据目录
│   ├── images/           # 图片下载目录
│   └── xianyu_radar.db   # SQLite 数据库
├── logs/                  # 日志目录
├── 闲鱼数据监控.xlsx      # Excel 报表
├── requirements.txt       # Python 依赖
├── run.bat               # Windows 快速启动
└── README.md
```

## 首次运行

1. **首次运行会自动打开浏览器**
2. **手动登录闲鱼账号**
3. **登录完成后按 Enter 开始采集**
4. **登录信息会自动保存，下次无需重复登录**

## Excel 报表字段

| 字段 | 说明 |
|------|------|
| 日期 | 采集日期 |
| 商品ID | 商品唯一标识 |
| 店铺名 | 卖家店铺名称 |
| 商品标题 | 商品名称 |
| 商品链接 | 商品页面链接 |
| 店铺链接 | 店铺页面链接 |
| 总销量 | 店铺累计销量 |
| 想要数 | 商品想要人数 |
| 浏览量 | 商品浏览次数 |
| 价格 | 商品价格 |
| 转化率(%) | 想要数/浏览量 |
| 主图 | 商品主图 URL/本地路径 |
| 商品图片 | 所有商品图片 URL/本地路径 |
| 商品描述 | 商品详细描述 |

## 性能优化建议

1. **关闭图片下载**（默认已关闭）：
   ```ini
   download_images=false
   ```
   可提升采集速度约 70%

2. **调整请求间隔**：根据网络状况调整
   ```ini
   delay_min=1
   delay_max=2
   ```

3. **使用无头模式**：
   ```ini
   headless=true
   ```

## 常见问题

### Q: 采集数据太慢怎么办？
A:
1. 确保关闭图片下载（`download_images=false`）
2. 减少请求间隔（`delay_min=1, delay_max=2`）
3. 使用无头模式（`headless=true`）

### Q: 某些字段数据为空？
A:
- 部分商品页面可能没有显示某些信息（如店铺销量）
- 页面加载过快导致 JS 未执行完成，可以增加超时时间

### Q: 如何实现自动定时采集？
A: 修改 `settings.txt`：
```ini
# 按固定间隔采集（每6小时）
scheduler_mode=interval
scheduler_interval=6

# 或按固定时间点采集
scheduler_mode=time
scheduler_times=09:00,18:00
```

## License

MIT License

## GitHub

https://github.com/hongfei8888/xianyushujujiankong
