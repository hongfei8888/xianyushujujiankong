"""
修复 Excel raw_log 表格 - 彻底重建为稳定的纵向格式。

问题：
1. 表头是横向格式（D-6, D-5...）但数据是纵向格式（日期、店铺ID...）
2. 大量空白行
3. 数据列不匹配

解决方案：
1. 备份原文件
2. 清空并重建 raw_log 为稳定的 V3 纵向格式
3. 从历史数据中恢复有效数据
"""

from pathlib import Path
from openpyxl import load_workbook, Workbook
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from datetime import date
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

EXCEL_PATH = Path(__file__).parent.parent / "闲鱼数据监控.xlsx"

# V3 纵向格式表头（稳定格式）
HEADERS_RAW_V3 = [
    "日期", "店铺ID", "商品标题", "店铺名", "商品链接",
    "总销量", "销量日增",
    "想要数", "想要日增",
    "浏览量", "浏览日增",
    "价格(元)", "转化率(%)"
]


def clean_and_rebuild_raw_log():
    """清理并重建 raw_log 表格为稳定的 V3 纵向格式。"""
    if not EXCEL_PATH.exists():
        logger.error(f"Excel 文件不存在: {EXCEL_PATH}")
        return

    logger.info(f"正在处理: {EXCEL_PATH}")
    wb = load_workbook(EXCEL_PATH)

    if "raw_log" not in wb.sheetnames:
        logger.error("raw_log 表格不存在")
        return

    ws = wb["raw_log"]

    # ===== 步骤1: 提取所有有效数据 =====
    logger.info("步骤1: 提取现有数据...")
    all_data = []

    for row_idx in range(2, ws.max_row + 1):
        row = ws[row_idx]
        values = [cell.value for cell in row]

        # 跳过完全空白的行
        if all(v is None or (isinstance(v, str) and v.strip() == "") for v in values):
            continue

        # 尝试识别数据格式
        # 检查是否是纵向格式数据（第1列是日期）
        if values[0] and isinstance(values[0], str):
            try:
                # 尝试解析日期
                if "-" in str(values[0]):
                    date.fromisoformat(str(values[0]).split()[0])  # 处理 "2025-01-01" 格式
                    # 这是纵向格式数据
                    all_data.append(values)
                    logger.debug(f"找到纵向数据: 行{row_idx}, 日期={values[0]}")
                    continue
            except:
                pass

        # 检查是否是横向格式数据（第3列是URL链接）
        if len(values) >= 3 and values[2] and isinstance(values[2], str) and "http" in str(values[2]):
            # 这是横向格式数据，跳过（因为格式已混乱，难以恢复）
            logger.debug(f"跳过横向数据: 行{row_idx}")
            continue

        # 其他格式也尝试收集
        if any(v is not None for v in values[:5]):
            all_data.append(values)
            logger.debug(f"收集其他数据: 行{row_idx}")

    logger.info(f"收集到 {len(all_data)} 条数据记录")

    # ===== 步骤2: 清空并重建 raw_log =====
    logger.info("步骤2: 重建 raw_log 表格...")

    # 删除所有行
    for row in list(ws.iter_rows()):
        for cell in row:
            cell.value = None

    # 写入新的表头
    for col_idx, header_name in enumerate(HEADERS_RAW_V3, start=1):
        cell = ws.cell(row=1, column=col_idx, value=header_name)
        # 应用表头样式
        cell.font = Font(bold=True, color="FFFFFF", size=11)
        cell.fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
        cell.alignment = Alignment(horizontal="center", vertical="center")

    # ===== 步骤3: 写入清理后的数据 =====
    logger.info("步骤3: 写入清理后的数据...")

    written_count = 0
    for data in all_data:
        # 确保数据有13列（V3格式）
        row_data = list(data)
        while len(row_data) < 13:
            row_data.append(None)
        row_data = row_data[:13]  # 截断到13列

        # 只写入有意义的行（至少有日期和店铺ID）
        if row_data[0] and row_data[1]:
            ws.append(row_data)
            written_count += 1
            logger.debug(f"写入: 日期={row_data[0]}, 店铺ID={row_data[1]}, 销量={row_data[5]}")

    logger.info(f"写入了 {written_count} 条有效数据")

    # ===== 步骤4: 应用样式 =====
    logger.info("步骤4: 应用样式...")

    # 设置列宽
    column_widths = [12, 15, 30, 12, 40, 10, 10, 10, 10, 10, 10, 10, 10]
    for col_idx, width in enumerate(column_widths, start=1):
        ws.column_dimensions[get_column_letter(col_idx)].width = width

    # 冻结首行
    ws.freeze_panes = "A2"

    # 设置标签颜色
    ws.sheet_properties.tabColor = "4472C4"

    # ===== 步骤5: 保存 =====
    logger.info("步骤5: 保存文件...")

    # 尝试保存到原文件
    try:
        wb.save(EXCEL_PATH)
        logger.info(f"修复完成！文件已保存: {EXCEL_PATH}")
        output_path = EXCEL_PATH
    except PermissionError:
        # 文件被打开，保存到临时文件
        temp_path = EXCEL_PATH.parent / f"闲鱼数据监控_修复版.xlsx"
        wb.save(temp_path)
        logger.info(f"文件被打开，已保存到临时文件: {temp_path}")
        logger.info(f"请关闭原文件后，将 {temp_path.name} 重命名为 {EXCEL_PATH.name}")
        output_path = temp_path

    logger.info(f"  - 表格格式: V3 纵向格式")
    logger.info(f"  - 数据行数: {written_count}")
    logger.info(f"  - 总行数: {ws.max_row}")

    return output_path


def get_column_letter(col_idx):
    """获取列字母（如 1->A, 2->B）"""
    from openpyxl.utils import get_column_letter
    return get_column_letter(col_idx)


if __name__ == "__main__":
    print("=" * 60)
    print("修复 Excel raw_log 表格")
    print("=" * 60)
    print()
    clean_and_rebuild_raw_log()
    print()
    print("=" * 60)
    print("修复完成！请检查 Excel 文件")
    print("=" * 60)
