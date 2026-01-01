import argparse
import asyncio
import json
import logging
import random
import sys
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, urlparse

from tqdm import tqdm

from .crawler import Crawler
from .db import get_conn, upsert_daily_metric
from .parser import parse_product_info, parse_shop_homepage, parse_user_id, parse_product_id, download_product_images
from .reporter import generate_report
from .snapshot import save_snapshot
from .excel_writer import append_daily_log, update_trend_view
from .exporter import export_dashboard

# 获取项目根目录（核心代码的上一级）
PROJECT_ROOT = Path(__file__).parent.parent
SHOPS_TXT_PATH = PROJECT_ROOT / "配置文件夹/shops.txt"
SETTINGS_PATH = PROJECT_ROOT / "配置文件夹/settings.txt"
LOGS_DIR = PROJECT_ROOT / "logs"
LOG_FILE = LOGS_DIR / "crawler.log"

# 默认配置
DEFAULT_CONFIG = {
    "headless": False,
    "timeout_ms": 10000,  # 减少超时时间到10秒
    "user_data_dir": str(PROJECT_ROOT / "data/chromium_profile"),
    "delay_min": 1,  # 减少最小延迟
    "delay_max": 2,  # 减少最大延迟
    "no_login_check": False,
    "download_images": False,  # 是否下载图片到本地
    # 自动采集调度配置
    "scheduler_mode": "disabled",  # disabled, interval, time
    "scheduler_interval": 6,  # 采集间隔（小时）
    "scheduler_times": "09:00,18:00",  # 每天采集时间
}


def setup_logging() -> logging.Logger:
    """设置日志系统."""
    LOGS_DIR.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger("xianyu_radar")
    logger.setLevel(logging.INFO)

    # 清除已有的 handlers
    logger.handlers.clear()

    # 文件处理器
    file_handler = logging.FileHandler(LOG_FILE, encoding="utf-8")
    file_handler.setLevel(logging.INFO)
    file_formatter = logging.Formatter('%(asctime)s [%(levelname)s] %(message)s')
    file_handler.setFormatter(file_formatter)

    # 控制台处理器
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_formatter = logging.Formatter('[%(levelname)s] %(message)s')
    console_handler.setFormatter(console_formatter)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)

    return logger


logger = setup_logging()


def safe_print(msg: str) -> None:
    """避免控制台编码问题导致崩溃，同时输出到日志."""
    logger.info(msg)


def load_settings(path: Path = SETTINGS_PATH) -> Dict[str, Any]:
    """从 settings.txt 加载配置."""
    settings = DEFAULT_CONFIG.copy()

    if not path.exists():
        # 创建默认配置文件
        save_settings(settings, path)
        return settings

    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" in line:
                key, value = line.split("=", 1)
                key = key.strip().lower()
                value = value.strip()

                if key in ["headless", "no_login_check", "download_images"]:
                    settings[key] = value.lower() in ["true", "1", "yes"]
                elif key in ["timeout_ms", "delay_min", "delay_max", "scheduler_interval"]:
                    settings[key] = int(value)
                else:
                    settings[key] = value

    return settings


def save_settings(settings: Dict[str, Any], path: Path = SETTINGS_PATH) -> None:
    """保存配置到 settings.txt."""
    # 确保 config 目录存在
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as f:
        f.write("# ==================== 闲鱼雷达配置文件 ====================\n\n")

        f.write("# ----- 浏览器配置 -----\n")
        f.write(f"# headless: 是否无头模式 (true/false)\n")
        f.write(f"# timeout_ms: 页面加载超时时间(毫秒)\n")
        f.write(f"# user_data_dir: 浏览器用户数据目录\n\n")
        f.write(f"headless={settings['headless']}\n")
        f.write(f"timeout_ms={settings['timeout_ms']}\n")
        f.write(f"user_data_dir={settings['user_data_dir']}\n\n")

        f.write("# ----- 采集配置 -----\n")
        f.write(f"# delay_min/delay_max: 请求间隔范围(秒)\n")
        f.write(f"# no_login_check: 跳过登录确认 (true/false)\n")
        f.write(f"# download_images: 是否下载商品图片到本地 (true/false)\n\n")
        f.write(f"delay_min={settings['delay_min']}\n")
        f.write(f"delay_max={settings['delay_max']}\n")
        f.write(f"no_login_check={settings['no_login_check']}\n")
        f.write(f"download_images={settings['download_images']}\n\n")

        f.write("# ----- 自动采集调度配置 -----\n")
        f.write(f"# scheduler_mode: 调度模式\n")
        f.write(f"#   - disabled: 禁用自动采集（默认）\n")
        f.write(f"#   - interval: 按固定间隔采集\n")
        f.write(f"#   - time: 按固定时间点采集\n")
        f.write(f"# scheduler_interval: 采集间隔（小时），仅当 scheduler_mode=interval 时有效\n")
        f.write(f"# scheduler_times: 每天采集时间（逗号分隔），仅当 scheduler_mode=time 时有效\n\n")
        f.write(f"scheduler_mode={settings['scheduler_mode']}\n")
        f.write(f"scheduler_interval={settings['scheduler_interval']}\n")
        f.write(f"scheduler_times={settings['scheduler_times']}\n")


def load_links_from_txt(path: Path = SHOPS_TXT_PATH) -> List[str]:
    """从 shops.txt 读取商品链接，自动去重."""
    if not path.exists():
        logger.error(f"错误: {path} 文件不存在，请先创建并添加商品链接。")
        logger.info(f"提示: 请在 {path} 文件中添加闲鱼商品链接（每行一个）")
        # 确保 config 目录存在
        path.parent.mkdir(parents=True, exist_ok=True)
        return []

    links = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            links.append(line)

    # 去重并保持顺序
    seen = set()
    unique_links = []
    for link in links:
        if link not in seen:
            seen.add(link)
            unique_links.append(link)

    if len(links) != len(unique_links):
        logger.info(f"检测到 {len(links) - len(unique_links)} 个重复链接，已自动去重")

    return unique_links


def is_shop_url(url: str) -> bool:
    """判断URL是否为闲鱼店铺主页链接."""
    # 店铺主页通常包含 /shop/ 或 userId 参数
    return "/shop/" in url or "userId=" in url or "shop/" in url


def extract_shop_id(url: str) -> Optional[str]:
    """从URL中提取店铺ID."""
    try:
        # 从商品链接中提取 userId
        qs = parse_qs(urlparse(url).query)
        if "userId" in qs:
            return qs["userId"][0]

        # 从店铺主页链接中提取（如 /shop/xxx）
        if "/shop/" in url:
            parts = url.split("/shop/")
            if len(parts) > 1:
                shop_part = parts[1].split("?")[0].split("/")[0]
                if shop_part:
                    return shop_part

        # 从其他格式的URL中提取
        if "shop_id" in qs:
            return qs["shop_id"][0]

        return None
    except Exception:
        return None


def derive_shop_id(url: str) -> str:
    """从 URL 中提取商品/店铺 ID."""
    shop_id = extract_shop_id(url)
    if shop_id:
        return shop_id
    # 如果无法提取 ID，返回 URL 的哈希值作为唯一标识
    return str(hash(url))


async def check_login_status(page: Any) -> bool:
    """检测是否已登录闲鱼."""
    try:
        # 检查页面是否存在登录按钮或未登录元素
        # 这里通过检查是否有"登录"按钮来判断
        login_btn = await page.query_selector('text="登录"')
        if login_btn:
            return False

        # 或者检查 URL 是否跳转到登录页
        current_url = page.url
        if "login" in current_url.lower():
            return False

        return True
    except Exception:
        # 如果检测失败，返回 False，保守处理
        return False


async def run(settings: Dict[str, Any]) -> None:
    """主运行函数."""
    # 从 shops.txt 读取链接
    links = load_links_from_txt()

    if not links:
        logger.error("未找到有效的商品链接，程序退出。")
        logger.error("请在 shops.txt 中添加闲鱼商品链接（每行一个）。")
        return

    logger.info(f"从 shops.txt 读取到 {len(links)} 个有效链接（已去重）")

    # 构建浏览器配置
    browser_config = {
        "browser": {
            "headless": settings["headless"],
            "default_timeout_ms": settings["timeout_ms"],
            "user_data_dir": settings["user_data_dir"]
        }
    }

    crawler = Crawler(browser_config)

    start_err = await crawler.start()
    if start_err:
        logger.error(str(start_err))
        return

    today_str = date.today().isoformat()
    conn = get_conn()
    excel_rows = []

    # 使用进度条
    with tqdm(total=len(links), desc="采集进度", unit="个") as pbar:
        for idx, url in enumerate(links):
            shop_id = derive_shop_id(url)
            shop_name = url

            try:
                page, open_err = await crawler.open_page(url)
                if open_err:
                    logger.error(str(open_err))
                    pbar.update(1)
                    continue

                pbar.set_postfix_str(f"ID: {shop_id}")

                # 首次链接处理登录确认
                if idx == 0:
                    skip_login = settings.get("no_login_check", False)

                    if not skip_login:
                        # 检测登录态
                        is_logged_in = await check_login_status(page)

                        if not is_logged_in:
                            logger.info("检测到未登录，请在弹出的浏览器中手动登录闲鱼。")
                            logger.info("登录信息会保存在 user_data_dir，下次运行无需重复登录。")
                            await asyncio.to_thread(input, "登录完成后停留在店铺页，按 Enter 开始解析...")
                        else:
                            logger.info("检测到已登录状态，跳过登录确认。")
                    else:
                        logger.info("已跳过登录确认检查（配置了 no_login_check=true）")
                else:
                    # 移除固定等待，DOM 加载完成后立即解析
                    pass

                logger.debug(f"[{shop_id}] 准备保存快照并解析")
                snapshot_path = await save_snapshot(page, shop_id)
                logger.debug(f"[{shop_id}] 快照已保存: {snapshot_path}")

                # 初始化 product_id 为 None（店铺主页可能没有商品ID）
                product_id = None

                # 判断是店铺主页还是商品页面，使用不同的解析方式
                if is_shop_url(url):
                    logger.info(f"[{shop_id}] 检测到店铺主页链接，使用店铺解析")
                    result = await parse_shop_homepage(page)
                    # 店铺主页的数据结构不同，需要适配
                    logger.info(f"[{shop_id}] 解析结果: shop={result.get('shop_name')}, sales={result.get('total_sales')}, status={result.get('status')}")
                else:
                    result = await parse_product_info(page)

                    # 从页面中获取真实的 userId 作为店铺ID
                    user_id_result = await parse_user_id(page)
                    if user_id_result.get("user_id"):
                        real_shop_id = user_id_result["user_id"]
                        logger.info(f"[{shop_id}] 真实店铺ID: {real_shop_id}")
                        # 更新 shop_id 为真实的 userId
                        shop_id = real_shop_id

                    # 获取商品ID
                    product_id_result = await parse_product_id(page)
                    product_id = product_id_result.get("product_id")
                    if product_id:
                        logger.info(f"[{shop_id}] 商品ID: {product_id}")

                    logger.info(f"[{shop_id}] 解析结果: title={result.get('title')}, shop={result.get('shop_name')}, sales={result.get('total_sales')}, wants={result.get('want_count')}, views={result.get('view_count')}, price={result.get('price')}, status={result.get('status')}")

                # 下载商品图片到本地（在数据库和Excel操作之前执行）
                local_main_image = None
                local_images_list = []
                images = result.get("images")

                # 检查是否启用图片下载
                should_download_images = settings.get("download_images", False)

                if should_download_images and images and isinstance(images, list) and len(images) > 0:
                    try:
                        # 使用 product_id 作为文件夹名，如果没有则使用 shop_id
                        folder_id = product_id if product_id else shop_id
                        logger.info(f"[{shop_id}] 开始下载 {len(images)} 张图片...")
                        download_result = await download_product_images(
                            product_id=folder_id,
                            images=images,
                            page=page,  # 传入 page 对象以保留浏览器上下文
                            base_dir=str(PROJECT_ROOT / "data" / "images"),
                            max_count=10  # 最多下载 10 张
                        )
                        if download_result.get("local_paths"):
                            logger.info(f"[{shop_id}] 图片下载成功: {len(download_result['local_paths'])} 张")
                            # 第一张图片作为主图
                            if len(download_result['local_paths']) > 0:
                                local_main_image = download_result['local_paths'][0]
                            # 所有下载的图片列表
                            local_images_list = download_result['local_paths']
                        if download_result.get("failed"):
                            logger.debug(f"[{shop_id}] 图片下载失败: {len(download_result['failed'])} 张")
                    except Exception as img_err:
                        logger.warning(f"[{shop_id}] 图片下载出错: {img_err}")

                # 使用本地路径（优先）或URL作为主图和商品图片
                final_main_image = local_main_image if local_main_image else result.get("main_image")
                final_images = json.dumps(local_images_list, ensure_ascii=False) if local_images_list else result.get("images")

                record = upsert_daily_metric(
                    conn=conn,
                    shop_id=shop_id,
                    date=today_str,
                    total_sales=result.get("total_sales"),
                    want_count=result.get("want_count"),
                    view_count=result.get("view_count"),
                    price=result.get("price"),
                    title=result.get("title"),
                    shop_name=result.get("shop_name"),
                    product_url=url,
                    status=result.get("status") or "unknown",
                    title_raw=result.get("title_raw"),
                    shop_raw=result.get("shop_raw"),
                    sales_raw=result.get("sales_raw"),
                    want_raw=result.get("want_raw"),
                    view_raw=result.get("view_raw"),
                    price_raw=result.get("price_raw"),
                    shop_url=result.get("shop_url"),
                    main_image=final_main_image,
                    images=final_images,
                    description=result.get("description"),
                    product_id=product_id,
                )

                # 准备 Excel 行
                excel_rows.append({
                    "date": today_str,
                    "shop_id": shop_id,
                    "product_id": product_id,
                    "shop_name": result.get("shop_name") or shop_name,
                    "title": result.get("title"),
                    "product_url": url,
                    "shop_url": result.get("shop_url"),
                    "total_sales": result.get("total_sales"),
                    "want_count": result.get("want_count"),
                    "view_count": result.get("view_count"),
                    "price": result.get("price"),
                    "delta": record.get("delta"),
                    "delta_want": record.get("delta_want"),
                    "delta_view": record.get("delta_view"),
                    "main_image": final_main_image,
                    "images": final_images,
                    "description": result.get("description"),
                })
            except Exception as exc:
                logger.error(f"[{shop_id}] 采集过程中出错: {exc}")
            finally:
                try:
                    if 'page' in locals() and page:
                        await page.close()
                except Exception:
                    pass

            pbar.update(1)

            # 间隔延迟
            if idx < len(links) - 1:
                delay = random.uniform(settings["delay_min"], settings["delay_max"])
                logger.debug(f"休眠 {delay:.1f}s 后访问下一家店铺...")
                await asyncio.sleep(delay)

    close_err = await crawler.close()
    if close_err:
        logger.error(str(close_err))

    # 写入 Excel
    logger.info("正在写入 Excel...")
    for row in excel_rows:
        try:
            append_daily_log(
                date=row["date"],
                shop_id=row["shop_id"],
                shop_name=row["shop_name"],
                title=row.get("title"),
                product_url=row.get("product_url"),
                total_sales=row["total_sales"],
                want_count=row.get("want_count"),
                view_count=row.get("view_count"),
                price=row.get("price"),
                delta=row["delta"],
                delta_want=row.get("delta_want"),
                delta_view=row.get("delta_view"),
                shop_url=row.get("shop_url"),
                main_image=row.get("main_image"),
                images=row.get("images"),
                description=row.get("description"),
                product_id=row.get("product_id"),  # 添加商品ID
            )
        except Exception as exc:
            logger.error(f"[{row['shop_id']}] 写入 Excel 失败: {exc}")

    # 更新趋势视图
    try:
        update_trend_view()
        logger.info("趋势视图已更新")
    except Exception as exc:
        logger.error(f"更新趋势视图失败: {exc}")

    # 生成日报
    report_path = generate_report(conn, today_str)
    logger.info(f"日报已生成: {report_path}")

    # 导出 dashboard JSON
    try:
        dashboard_path = export_dashboard(conn)
        logger.info(f"dashboard 已导出: {dashboard_path}")
    except Exception as exc:
        logger.error(f"导出 dashboard 失败: {exc}")

    logger.info(f"所有任务完成！日志文件: {LOG_FILE}")
    return True


async def run_collection(settings: Optional[Dict[str, Any]] = None) -> bool:
    """
    供调度器调用的采集函数

    Args:
        settings: 可选的配置字典，如果为None则从settings.txt加载

    Returns:
        bool: 采集是否成功
    """
    if settings is None:
        settings = load_settings()

    try:
        await run(settings)
        return True
    except Exception as e:
        logger.error(f"采集任务失败: {e}")
        return False


def main() -> None:
    """入口函数，解析命令行参数并运行."""
    parser = argparse.ArgumentParser(description="闲鱼爆品雷达 - 采集闲鱼商品销量数据")
    parser.add_argument("--no-login-check", action="store_true", help="跳过登录确认")
    parser.add_argument("--headless", action="store_true", help="无头模式运行（不显示浏览器）")
    parser.add_argument("--scheduler", action="store_true", help="启动定时自动采集调度器")
    args = parser.parse_args()

    # 如果启动调度器
    if args.scheduler:
        from . import scheduler
        asyncio.run(scheduler.main())
        return

    # 加载配置
    settings = load_settings()

    # 命令行参数优先级高于配置文件
    if args.no_login_check:
        settings["no_login_check"] = True
    if args.headless:
        settings["headless"] = True

    logger.info("=== 闲鱼爆品雷达启动 ===")
    logger.info(f"配置: headless={settings['headless']}, no_login_check={settings['no_login_check']}")
    logger.info(f"请求间隔: {settings['delay_min']}-{settings['delay_max']}秒")

    asyncio.run(run(settings))


if __name__ == "__main__":
    main()
