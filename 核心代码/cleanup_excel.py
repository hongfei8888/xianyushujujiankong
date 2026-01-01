"""
清理 Excel 文件中多余的 raw_log_new_* 表格。

只保留一个有效的 raw_log_new 表格（如果 raw_log 不存在或格式不对），
删除其他空的或重复的 raw_log_new_* 表格。
"""

from pathlib import Path
from openpyxl import load_workbook
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

EXCEL_PATH = Path(__file__).parent.parent / "闲鱼数据监控.xlsx"
RAW_SHEET = "raw_log"
RAW_SHEET_FALLBACK = "raw_log_new"

# 最新表头：横向对比格式（V5）
HEADERS_RAW_LATEST = [
    "店铺名", "商品标题", "商品链接",
    "D-6", "D-5", "D-4", "D-3", "D-2", "D-1", "今日",
    "今日日增", "今日想要", "今日浏览", "价格(元)", "转化率(%)"
]


def cleanup_extra_sheets(dry_run: bool = True):
    """清理多余的 raw_log_new_* 表格。

    Args:
        dry_run: 如果为 True，只显示将要删除的表格，不实际删除。
    """
    if not EXCEL_PATH.exists():
        logger.error(f"Excel 文件不存在: {EXCEL_PATH}")
        return

    wb = load_workbook(EXCEL_PATH)

    # 检查所有 sheets
    all_sheets = wb.sheetnames
    logger.info(f"当前表格列表: {all_sheets}")

    # 找出所有 raw_log_new* 表格
    fallback_sheets = [sn for sn in all_sheets if sn.startswith(RAW_SHEET_FALLBACK)]
    logger.info(f"找到 {len(fallback_sheets)} 个 raw_log_new* 表格: {fallback_sheets}")

    # 检查 raw_log 是否有有效表头
    raw_log_valid = False
    if RAW_SHEET in wb.sheetnames:
        ws = wb[RAW_SHEET]
        header = [cell.value for cell in ws[1]] if ws.max_row >= 1 else []
        if header == HEADERS_RAW_LATEST:
            raw_log_valid = True
            logger.info(f"raw_log 表头有效，可以删除所有 raw_log_new* 表格")
        else:
            logger.info(f"raw_log 表头无效: {header[:3]}...")

    # 确定要保留的 fallback sheet
    keep_fallback = None
    if not raw_log_valid and fallback_sheets:
        # 找到一个有效的 fallback sheet 来保留
        for sn in fallback_sheets:
            ws = wb[sn]
            header = [cell.value for cell in ws[1]] if ws.max_row >= 1 else []
            if header == HEADERS_RAW_LATEST:
                # 检查是否有数据
                if ws.max_row > 1:  # 有数据行
                    keep_fallback = sn
                    logger.info(f"保留有效且有数据的 fallback sheet: {sn} ({ws.max_row} 行)")
                    break
                elif keep_fallback is None:  # 至少保留一个（即使是空的）
                    keep_fallback = sn
                    logger.info(f"保留 fallback sheet（第一个，即使为空）: {sn}")

    # 确定要删除的表格
    sheets_to_delete = []
    if raw_log_valid:
        # raw_log 有效，删除所有 fallback sheets
        sheets_to_delete = fallback_sheets
    elif keep_fallback:
        # 保留一个 fallback，删除其他
        sheets_to_delete = [sn for sn in fallback_sheets if sn != keep_fallback]

    logger.info(f"将删除 {len(sheets_to_delete)} 个表格: {sheets_to_delete}")

    if not dry_run:
        for sn in sheets_to_delete:
            wb.remove(wb[sn])
            logger.info(f"已删除: {sn}")

        # 保存
        wb.save(EXCEL_PATH)
        logger.info(f"已保存清理后的文件: {EXCEL_PATH}")
        logger.info(f"剩余表格: {wb.sheetnames}")
    else:
        logger.info("[DRY RUN] 未实际删除，使用 dry_run=False 来执行删除")

    return sheets_to_delete


if __name__ == "__main__":
    import sys

    # 默认是 dry_run，需要传入 --force 参数来实际执行
    dry_run = "--force" not in sys.argv

    if dry_run:
        print("=" * 50)
        print("DRY RUN 模式 - 只显示将要删除的表格")
        print("使用 --force 参数来实际执行删除")
        print("python cleanup_excel.py --force")
        print("=" * 50)
    else:
        print("=" * 50)
        print("警告：即将删除多余的表格！")
        print("=" * 50)

    cleanup_extra_sheets(dry_run=dry_run)
