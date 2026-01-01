"""
闲鱼爆品雷达调度器启动脚本

此文件作为调度器入口，导入并运行核心代码模块
"""
import sys
from pathlib import Path

# 将项目根目录添加到 Python 路径
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

# 导入并运行核心模块
if __name__ == "__main__":
    from 核心代码 import scheduler
    import asyncio
    asyncio.run(scheduler.main())
