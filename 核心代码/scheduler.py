"""
定时自动采集调度器

从 settings.txt 读取调度配置：
- scheduler_mode=disabled  禁用自动采集
- scheduler_mode=interval  按固定间隔采集
- scheduler_mode=time      按固定时间点采集

使用方式：
1. 在 settings.txt 中配置 scheduler_mode
2. 运行: python scheduler.py
3. 或者: python main.py --scheduler
"""

import argparse
import asyncio
import logging
import signal
import sys
from datetime import datetime, time
from pathlib import Path
from typing import Optional

# 获取项目根目录
PROJECT_ROOT = Path(__file__).parent.parent

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(PROJECT_ROOT / "data/scheduler.log", encoding="utf-8"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger("xianyu_scheduler")


class Scheduler:
    """定时自动采集调度器"""

    def __init__(self, interval_hours: Optional[int] = None, daily_times: Optional[list] = None):
        """
        初始化调度器

        Args:
            interval_hours: 采集间隔（小时），例如 6 表示每6小时采集一次
            daily_times: 每天采集时间列表，例如 ["09:00", "18:00"] 表示每天9点和18点采集
        """
        self.interval_hours = interval_hours
        self.daily_times = daily_times
        self.running = True

        # 注册信号处理，优雅退出
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)

    def _signal_handler(self, signum, frame):
        """处理退出信号"""
        logger.info(f"收到信号 {signum}，正在停止调度器...")
        self.running = False

    async def run_once(self) -> bool:
        """
        执行一次采集任务

        Returns:
            bool: 采集是否成功
        """
        try:
            logger.info("=" * 60)
            logger.info(f"开始采集任务: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

            # 导入采集模块（避免循环导入）
            from .main import run_collection

            result = await run_collection()

            if result:
                logger.info("采集任务完成")
                return True
            else:
                logger.warning("采集任务完成，但部分数据可能失败")
                return False

        except Exception as e:
            logger.error(f"采集任务出错: {e}", exc_info=True)
            return False

    async def run_by_interval(self):
        """按固定间隔运行采集"""
        logger.info(f"调度器启动：每隔 {self.interval_hours} 小时采集一次")

        while self.running:
            # 执行采集
            await self.run_once()

            # 计算下次采集时间
            if self.interval_hours:
                next_time = datetime.now()
                logger.info(f"下次采集时间: {next_time.strftime('%Y-%m-%d %H:%M:%S')}")

                # 等待指定时间
                wait_seconds = self.interval_hours * 3600
                logger.info(f"等待 {self.interval_hours} 小时后进行下次采集...")

                # 分段等待，以便及时响应停止信号
                while wait_seconds > 0 and self.running:
                    sleep_time = min(wait_seconds, 60)  # 每次最多等待60秒
                    await asyncio.sleep(sleep_time)
                    wait_seconds -= sleep_time

        logger.info("调度器已停止")

    async def run_by_schedule(self):
        """按固定时间点运行采集"""
        logger.info(f"调度器启动：每天 {', '.join(self.daily_times)} 采集")

        while self.running:
            now = datetime.now()
            current_time = now.strftime("%H:%M")

            # 检查是否到了采集时间
            if current_time in self.daily_times:
                await self.run_once()

                # 避免同一分钟内重复执行
                await asyncio.sleep(60)
            else:
                # 计算下次采集时间
                next_times = []
                for t in self.daily_times:
                    hour, minute = map(int, t.split(":"))
                    next_run = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
                    if next_run <= now:
                        next_run = next_run.replace(day=next_run.day + 1)
                    next_times.append(next_run)

                if next_times:
                    next_run = min(next_times)
                    wait_seconds = (next_run - now).total_seconds()
                    logger.info(f"下次采集时间: {next_run.strftime('%Y-%m-%d %H:%M:%S')}，等待 {int(wait_seconds // 3600)} 小时 {int((wait_seconds % 3600) // 60)} 分钟...")

                    # 分段等待
                    while wait_seconds > 0 and self.running:
                        sleep_time = min(wait_seconds, 60)
                        await asyncio.sleep(sleep_time)
                        wait_seconds -= sleep_time
                        # 每分钟检查一次时间
                        if wait_seconds <= 60:
                            now = datetime.now()
                            if now.strftime("%H:%M") in self.daily_times:
                                break

        logger.info("调度器已停止")

    async def run(self):
        """运行调度器"""
        if self.interval_hours:
            await self.run_by_interval()
        elif self.daily_times:
            await self.run_by_schedule()
        else:
            logger.error("未指定采集间隔或时间，调度器无法启动")
            return


def load_scheduler_settings():
    """从 settings.txt 加载调度配置"""
    from .main import load_settings

    settings = load_settings()
    mode = settings.get("scheduler_mode", "disabled")

    if mode == "disabled":
        return None, None
    elif mode == "interval":
        interval = settings.get("scheduler_interval", 6)
        return interval, None
    elif mode == "time":
        times_str = settings.get("scheduler_times", "09:00,18:00")
        times = [t.strip() for t in times_str.split(",")]
        return None, times
    else:
        logger.error(f"未知的调度模式: {mode}")
        return None, None


async def main():
    """主函数"""
    parser = argparse.ArgumentParser(description="闲鱼爆品雷达 - 定时采集调度器")
    parser.add_argument("--once", action="store_true", help="只执行一次采集，不启动调度器")
    args = parser.parse_args()

    # 从 settings.txt 加载配置
    interval_hours, daily_times = load_scheduler_settings()

    # 如果未启用调度
    if interval_hours is None and daily_times is None:
        logger.info("自动采集未启用")
        logger.info("请在 settings.txt 中设置 scheduler_mode：")
        logger.info("  scheduler_mode=interval  # 按固定间隔采集")
        logger.info("  scheduler_mode=time      # 按固定时间点采集")
        return

    # 如果只执行一次
    if args.once:
        scheduler = Scheduler(interval_hours, daily_times)
        await scheduler.run_once()
        return

    # 启动调度器
    scheduler = Scheduler(interval_hours, daily_times)
    await scheduler.run()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("程序被用户中断")
    except Exception as e:
        logger.error(f"程序异常退出: {e}", exc_info=True)
        sys.exit(1)
