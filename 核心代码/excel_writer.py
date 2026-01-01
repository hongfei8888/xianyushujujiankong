"""
Excel writer for 闲鱼对标雷达.

Sheets:
- raw_log: 原始抓取日志，仅追加，不清理。
  最新字段：日期 | 店铺ID | 商品标题 | 店铺名 | 商品链接 | 总销量 | 想要数 | 浏览量 | 日增量
- raw_log_new*: 当 raw_log 表头被破坏时，新建 fallback，继续写入，不覆盖旧数据。
- daily_view: 每日决策视图，每次重建。
  字段：店铺名 | 昨日总销量 | 今日总销量 | 今日增量 | 连续增长天数 | 近7天累计
- trend_7d: 近7天总销量走势，每次重建。
  字段：店铺名 | D-6 | D-5 | D-4 | D-3 | D-2 | D-1 | 今日

健壮性：
- 运行前校验 Sheet 和表头；daily_view/trend_7d 若缺失或表头异常，自动重建。
- raw_log 表头异常时，新建 raw_log_new（或 raw_log_new_1）继续写入，旧数据保留。
- 自动升级旧表头到新格式

计算：
- 连续增长天数：从目标日往前，delta>0 连续计数，遇到 <=0 或 None 终止。
- 近7天累计：目标日及之前最新 7 条 delta 之和（忽略 None，不足 7 条按实际）。
- 昨日/今日总销量：精确匹配目标日；昨日取目标日前最新一条。
- 趋势：D-6..D0 的 total_sales。

条件格式：
- daily_view 的第 4 列（今日增量，D 列）：
  >0 绿色；>=10 红色加粗；=0 灰色。
"""

from datetime import date, timedelta
from pathlib import Path
from typing import Dict, List, Optional
import logging

logger = logging.getLogger(__name__)

from openpyxl import Workbook, load_workbook
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import (
    Font,
    Alignment,
    PatternFill,
    Border,
    Side,
    NamedStyle,
)

# 获取项目根目录
PROJECT_ROOT = Path(__file__).parent.parent

EXCEL_PATH = PROJECT_ROOT / "闲鱼数据监控.xlsx"
RAW_SHEET = "raw_log"
RAW_SHEET_FALLBACK = "raw_log_new"
DAILY_SHEET = "daily_view"
TREND_SHEET = "trend_7d"
COMPARISON_SHEET = "对比视图"  # 新增：横向对比视图

# V3 纵向格式（稳定格式，作为最新格式）- 增强版包含图片和描述
HEADERS_RAW_LATEST = [
    "日期", "店铺名", "店铺ID", "店铺链接",
    "商品ID", "商品标题", "主图", "商品图片", "商品描述", "商品链接",
    "总销量", "销量日增",
    "想要数", "想要日增",
    "浏览量", "浏览日增",
    "价格(元)", "转化率(%)"
]
# V3 表头（包含日增量和转化率，有价格）
HEADERS_RAW_V3 = [
    "日期", "店铺名", "店铺ID", "店铺链接",
    "商品ID", "商品标题", "主图", "商品图片", "商品描述", "商品链接",
    "总销量", "销量日增",
    "想要数", "想要日增",
    "浏览量", "浏览日增",
    "价格(元)", "转化率(%)"
]
# V2 表头（包含想要数和浏览量，但没有日增量）
HEADERS_RAW_V2 = ["日期", "店铺ID", "店铺名", "总销量", "想要数", "浏览量", "日增量"]
# 旧表头（兼容性）
HEADERS_RAW_OLD = ["日期", "店铺ID", "店铺名", "总销量", "日增量"]
# 最旧表头
HEADERS_RAW_OLDEST = ["日期", "店铺ID", "总销量", "日增量"]

# 每日视图表头（增强版）
HEADERS_DAILY_LATEST = [
    "店铺名", "商品标题",
    "昨日总销量", "今日总销量", "销量日增",
    "昨日想要", "今日想要", "想要日增",
    "昨日浏览", "今日浏览", "浏览日增",
    "价格(元)", "转化率(%)", "连续增长天数", "近7天累计"
]
HEADERS_DAILY_OLD = ["店铺名", "昨日总销量", "今日总销量", "今日增量", "连续增长天数", "近7天累计"]

HEADERS_TREND = ["店铺名", "D-6", "D-5", "D-4", "D-3", "D-2", "D-1", "今日"]

# 对比视图表头：横向显示多天数据
# 格式：店铺名 | 商品标题 | 商品链接 | D-6销量 | D-6日增 | D-6想要 | D-6浏览 | ... | 今日销量 | 今日日增 | 今日想要 | 今日浏览 | 7天趋势 | 总增量 | 转化率 | 标签
def _build_comparison_headers(days: int = 7) -> List[str]:
    """构建对比视图表头，根据指定天数动态生成"""
    headers = ["店铺名", "商品标题", "商品链接"]
    for i in range(days - 1, -1, -1):
        if i == 0:
            day_label = "今日"
        else:
            day_label = f"D-{i}"
        # 每一天显示4列：销量、日增、想要、浏览
        headers.extend([f"{day_label}销量", f"{day_label}日增", f"{day_label}想要", f"{day_label}浏览"])
    headers.extend(["7天趋势", "总增量", "转化率(%)", "标签"])
    return headers

HEADERS_COMPARISON_7D = _build_comparison_headers(7)

# 表头映射：用于识别和升级
ALL_HEADERS = [HEADERS_RAW_LATEST, HEADERS_RAW_V3, HEADERS_RAW_V2, HEADERS_RAW_OLD, HEADERS_RAW_OLDEST]
ALL_HEADERS_DAILY = [HEADERS_DAILY_LATEST, HEADERS_DAILY_OLD]

# ===== Excel 样式定义 =====
# 边框样式
THIN_BORDER = Border(
    left=Side(style="thin", color="D3D3D3"),
    right=Side(style="thin", color="D3D3D3"),
    top=Side(style="thin", color="D3D3D3"),
    bottom=Side(style="thin", color="D3D3D3"),
)

# 表头填充色（淡蓝色）
HEADER_FILL = PatternFill(start_color="E8F4F8", end_color="E8F4F8", fill_type="solid")

# 表头字体样式
HEADER_FONT = Font(name="微软雅黑", size=11, bold=True, color="333333")

# 数据行字体样式
DATA_FONT = Font(name="微软雅黑", size=10, color="333333")

# 对齐方式
ALIGN_CENTER = Alignment(horizontal="center", vertical="center")
ALIGN_LEFT = Alignment(horizontal="left", vertical="center", wrap_text=True)
ALIGN_RIGHT = Alignment(horizontal="right", vertical="center")

# 条件格式颜色
COLOR_POSITIVE = "00AA00"  # 绿色
COLOR_HOT = "FF0000"  # 红色
COLOR_ZERO = "888888"  # 灰色
COLOR_NEGATIVE = "CC0000"  # 深红色


def _apply_header_style(ws) -> None:
    """应用表头样式：字体、填充、边框、对齐"""
    header_row = ws[1]
    for cell in header_row:
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.border = THIN_BORDER
        cell.alignment = ALIGN_CENTER


def _apply_data_style(ws, start_row: int = 2) -> None:
    """应用数据行样式：字体、边框、对齐"""
    for row in ws.iter_rows(min_row=start_row):
        for cell in row:
            # 对所有单元格应用统一样式，包括空单元格
            cell.font = DATA_FONT
            cell.border = THIN_BORDER
            # 第一列（日期）和文本列左对齐，数字列居中对齐
            col_idx = cell.column
            if col_idx in [1, 3, 4, 5]:  # 日期、商品标题、店铺名、商品链接
                cell.alignment = ALIGN_LEFT
            else:
                cell.alignment = ALIGN_CENTER


def _auto_adjust_column_width(ws, max_width: int = 50) -> None:
    """自动调整列宽"""
    for column in ws.columns:
        max_length = 0
        column_letter = column[0].column_letter

        for cell in column:
            try:
                if cell.value:
                    # 计算中文字符（占2个英文字符宽度）
                    cell_value = str(cell.value)
                    length = 0
                    for char in cell_value:
                        if '\u4e00' <= char <= '\u9fff':  # 中文字符
                            length += 2
                        else:
                            length += 1
                    max_length = max(max_length, length)
            except Exception:
                pass

        # 设置列宽，最小10，最大max_width
        adjusted_width = min(max(max_length + 2, 10), max_width)
        ws.column_dimensions[column_letter].width = adjusted_width


def _freeze_header(ws) -> None:
    """冻结首行"""
    ws.freeze_panes = "A2"


def _set_tab_color(ws, color: str = "4472C4") -> None:
    """设置工作表标签颜色"""
    ws.sheet_properties.tabColor = color


def _apply_conditional_formatting(ws) -> None:
    """应用条件格式到指定列"""
    from openpyxl.styles import Color
    from openpyxl.formatting.rule import ColorScaleRule

    # 对所有数据列应用渐变填充
    # 这里可以根据需要添加更多条件格式
    pass


def _style_sheet(ws, sheet_name: str) -> None:
    """对工作表应用完整的样式"""
    _apply_header_style(ws)
    _apply_data_style(ws)
    _auto_adjust_column_width(ws)
    _freeze_header(ws)

    # 根据工作表类型设置不同的标签颜色
    if sheet_name == RAW_SHEET or sheet_name.startswith(RAW_SHEET_FALLBACK):
        _set_tab_color(ws, "4472C4")  # 蓝色
    elif sheet_name == DAILY_SHEET:
        _set_tab_color(ws, "70AD47")  # 绿色
    elif sheet_name == TREND_SHEET:
        _set_tab_color(ws, "FFC000")  # 黄色
    elif sheet_name == COMPARISON_SHEET:
        _set_tab_color(ws, "E7B6E6")  # 紫色


def _ensure_workbook(path: Path = EXCEL_PATH) -> Workbook:
    if path.exists():
        wb = load_workbook(path)
    else:
        wb = Workbook()
        if wb.active:
            wb.remove(wb.active)

    # raw_log: ensure exists; if header broken, find or create fallback and use it
    target_sheet = RAW_SHEET
    if RAW_SHEET in wb.sheetnames:
        ws = wb[RAW_SHEET]
        header = [cell.value for cell in ws[1]] if ws.max_row >= 1 else []

        if header not in ALL_HEADERS:
            # header damaged, find existing fallback or create new one
            # 首先尝试复用已存在的 raw_log_new* 表格
            existing_fallback = None
            for sn in wb.sheetnames:
                if sn.startswith(RAW_SHEET_FALLBACK):
                    ws_fb = wb[sn]
                    fb_header = [cell.value for cell in ws_fb[1]] if ws_fb.max_row >= 1 else []
                    if fb_header == HEADERS_RAW_LATEST:
                        existing_fallback = sn
                        logger.info(f"[Excel] 复用已存在的 fallback sheet: {sn}")
                        break

            if existing_fallback:
                target_sheet = existing_fallback
            else:
                # 没有找到有效的 fallback，创建新的
                new_name = RAW_SHEET_FALLBACK
                idx = 1
                while new_name in wb.sheetnames:
                    idx += 1
                    new_name = f"{RAW_SHEET_FALLBACK}_{idx}"
                ws_new = wb.create_sheet(title=new_name)
                ws_new.append(HEADERS_RAW_LATEST)
                target_sheet = new_name
                logger.info(f"[Excel] 创建新的 fallback sheet: {new_name}")
        elif header == HEADERS_RAW_OLDEST:
            # 升级最旧表头到最新：需要插入多列
            ws.insert_cols(3, 5)  # 在第3列插入5列
            ws.cell(row=1, column=1, value="日期")
            ws.cell(row=1, column=2, value="店铺ID")
            ws.cell(row=1, column=3, value="商品标题")
            ws.cell(row=1, column=4, value="店铺名")
            ws.cell(row=1, column=5, value="商品链接")
            ws.cell(row=1, column=6, value="总销量")
            ws.cell(row=1, column=7, value="想要数")
            ws.cell(row=1, column=8, value="浏览量")
            ws.cell(row=1, column=9, value="日增量")
        elif header == HEADERS_RAW_OLD:
            # 升级旧表头到最新：需要插入商品标题、商品链接、想要数、浏览量
            ws.insert_cols(3, 2)  # 在第3列插入2列（商品标题、商品链接）
            ws.insert_cols(6, 2)  # 在原第6列（现在第8列）前插入2列（想要数、浏览量）
            ws.cell(row=1, column=1, value="日期")
            ws.cell(row=1, column=2, value="店铺ID")
            ws.cell(row=1, column=3, value="商品标题")
            ws.cell(row=1, column=4, value="店铺名")
            ws.cell(row=1, column=5, value="商品链接")
            ws.cell(row=1, column=6, value="总销量")
            ws.cell(row=1, column=7, value="想要数")
            ws.cell(row=1, column=8, value="浏览量")
            ws.cell(row=1, column=9, value="日增量")
        # HEADERS_RAW_V3 与 HEADERS_RAW_LATEST 相同，不需要升级
        elif header == HEADERS_RAW_V2:
            # 升级 v2 表头到最新：需要插入商品标题和商品链接
            ws.insert_cols(3, 2)  # 在第3列插入2列
            ws.cell(row=1, column=1, value="日期")
            ws.cell(row=1, column=2, value="店铺ID")
            ws.cell(row=1, column=3, value="商品标题")
            ws.cell(row=1, column=4, value="店铺名")
            ws.cell(row=1, column=5, value="商品链接")
            ws.cell(row=1, column=6, value="总销量")
            ws.cell(row=1, column=7, value="想要数")
            ws.cell(row=1, column=8, value="浏览量")
            ws.cell(row=1, column=9, value="日增量")
    else:
        ws_new = wb.create_sheet(title=RAW_SHEET)
        ws_new.append(HEADERS_RAW_LATEST)

    # ensure daily/trend exist and headers correct
    def ensure_sheet(name: str, headers: List[str], fallback_headers: List[str] = None):
        if name in wb.sheetnames:
            ws_tmp = wb[name]
            h = [cell.value for cell in ws_tmp[1]] if ws_tmp.max_row >= 1 else []
            # 支持旧版本表头的兼容
            if h != headers and (fallback_headers is None or h != fallback_headers):
                wb.remove(ws_tmp)
                ws_new = wb.create_sheet(title=name)
                ws_new.append(headers)
                return ws_new
            return ws_tmp
        ws_new = wb.create_sheet(title=name)
        ws_new.append(headers)
        return ws_new

    ensure_sheet(DAILY_SHEET, HEADERS_DAILY_LATEST, HEADERS_DAILY_OLD)
    ensure_sheet(TREND_SHEET, HEADERS_TREND)
    ensure_sheet(COMPARISON_SHEET, HEADERS_COMPARISON_7D)

    # 对所有工作表应用样式
    for sheet_name in wb.sheetnames:
        _style_sheet(wb[sheet_name], sheet_name)

    return wb


def _load_shop_names_from_raw(wb: Workbook) -> Dict[str, str]:
    names: Dict[str, str] = {}
    sheet_name = None
    if RAW_SHEET in wb.sheetnames:
        sheet_name = RAW_SHEET
    else:
        for sn in wb.sheetnames:
            if sn.startswith(RAW_SHEET_FALLBACK):
                sheet_name = sn
                break
    if not sheet_name:
        return names
    ws = wb[sheet_name]
    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row or all(v is None for v in row):
            continue
        header = [cell.value for cell in ws[1]] if ws.max_row >= 1 else []

        if len(row) >= 3:
            sid = row[1]
            # 根据表头类型选择店铺名列
            if header == HEADERS_RAW_LATEST:
                sname = row[3] if len(row) > 3 else sid
            elif "店铺名" in header:
                idx = header.index("店铺名")
                sname = row[idx] if len(row) > idx else sid
            else:
                sname = sid
            if sid:
                names[str(sid)] = sname if sname is not None else str(sid)
    return names


def append_daily_log(
    date_str: Optional[str] = None,
    shop_id: str = "",
    shop_name: str = "",
    total_sales: Optional[int] = None,
    want_count: Optional[int] = None,
    view_count: Optional[int] = None,
    delta: Optional[int] = None,
    delta_want: Optional[int] = None,
    delta_view: Optional[int] = None,
    price: Optional[int] = None,
    title: Optional[str] = None,
    product_url: Optional[str] = None,
    shop_url: Optional[str] = None,
    main_image: Optional[str] = None,
    images: Optional[list] = None,
    description: Optional[str] = None,
    product_id: Optional[str] = None,  # 新增商品ID参数
    path: Path = EXCEL_PATH,
    **kwargs,
) -> str:
    """追加一条日志到 raw_log（V3 纵向格式增强版）。

    简单的纵向追加格式，每条记录占一行。
    包含：基础数据 + 店铺链接 + 商品图片 + 商品描述
    """
    if date_str is None:
        date_str = kwargs.get("date") or date.today().isoformat()

    # 计算转化率（想要数/浏览量 * 100）
    conversion_rate = None
    if view_count and view_count > 0 and want_count is not None:
        conversion_rate = round(want_count / view_count * 100, 2)

    # 格式化价格（分 -> 元）
    price_yuan = None
    if price is not None:
        price_yuan = round(price / 100, 2)

    # 格式化图片列表为字符串（用分号分隔）
    images_str = None
    if images:
        if isinstance(images, list):
            images_str = "; ".join(str(img) for img in images)  # 将图片列表转换为分号分隔的字符串
        elif isinstance(images, str):
            # 如果已经是字符串（可能是JSON或分号分隔），直接使用
            images_str = images

    wb = _ensure_workbook(path)
    # choose raw or fallback
    sheet_name = RAW_SHEET if RAW_SHEET in wb.sheetnames else None
    if not sheet_name:
        for sn in wb.sheetnames:
            if sn.startswith(RAW_SHEET_FALLBACK):
                sheet_name = sn
                break
    ws = wb[sheet_name]

    # 检查表头类型
    header = [cell.value for cell in ws[1]] if ws.max_row >= 1 else []

    # 追加新行（V3 纵向格式增强版：18列，重排顺序）
    if header == HEADERS_RAW_LATEST or header == HEADERS_RAW_V3:
        # 新顺序：日期, 店铺名, 店铺ID, 店铺链接, 商品ID, 商品标题, 主图, 商品图片, 商品描述, 商品链接, 总销量, 销量日增, 想要数, 想要日增, 浏览量, 浏览日增, 价格, 转化率
        ws.append([date_str, shop_name, shop_id, shop_url,
                  product_id, title, main_image, images_str, description, product_url,
                  total_sales, delta,
                  want_count, delta_want,
                  view_count, delta_view,
                  price_yuan, conversion_rate])
    elif header == HEADERS_RAW_V2:
        ws.append([date_str, shop_id, shop_name, total_sales, want_count, view_count, delta])
    elif header == HEADERS_RAW_OLD:
        ws.append([date_str, shop_id, shop_name, total_sales, delta])
    else:
        # 最旧格式或其他
        ws.append([date_str, shop_id, total_sales, delta])

    try:
        wb.save(path)
        return str(path)
    except PermissionError:
        backup = path.with_name("闲鱼数据监控_backup.xlsx")
        wb.save(backup)
        print(f"[WARN] Cannot write {path}, saved to backup {backup}")
        return str(backup)


def _load_raw_logs(wb: Workbook) -> Dict[str, List[Dict[str, Optional[str]]]]:
    """
    读取 raw_log（或 fallback），返回 {shop_id: [{date, total, delta, name, want, view, title, url, delta_want, delta_view}, ...]}，按日期倒序。
    只支持纵向日志格式。
    """
    logs: Dict[str, List[Dict[str, Optional[str]]]] = {}
    sheet_name = None
    if RAW_SHEET in wb.sheetnames:
        sheet_name = RAW_SHEET
    else:
        for sn in wb.sheetnames:
            if sn.startswith(RAW_SHEET_FALLBACK):
                sheet_name = sn
                break
    if not sheet_name:
        return logs
    ws = wb[sheet_name]

    # 检测表头类型
    header = [cell.value for cell in ws[1]] if ws.max_row >= 1 else []

    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row or all(v is None for v in row):
            continue

        # HEADERS_RAW_LATEST 和 HEADERS_RAW_V3 现在是相同的（18列重排版）
        if header == HEADERS_RAW_LATEST or header == HEADERS_RAW_V3:
            # 新格式（18列）：日期, 店铺名, 店铺ID, 店铺链接, 商品ID, 商品标题, 主图, 商品图片, 商品描述, 商品链接, 总销量, 销量日增, 想要数, 想要日增, 浏览量, 浏览日增, 价格, 转化率
            if len(row) < 11:  # 至少需要11列基础数据
                continue

            # 读取前18列（按新顺序）
            date_str = row[0]
            shop_name = row[1]
            shop_id = row[2]
            shop_url = row[3] if len(row) > 3 else None
            product_id = row[4] if len(row) > 4 else None
            title = row[5]
            main_image = row[6] if len(row) > 6 else None
            images_str = row[7] if len(row) > 7 else None
            description = row[8] if len(row) > 8 else None
            product_url = row[9]
            total = row[10]
            delta = row[11] if len(row) > 11 else None
            want = row[12] if len(row) > 12 else None
            delta_want = row[13] if len(row) > 13 else None
            view = row[14] if len(row) > 14 else None
            delta_view = row[15] if len(row) > 15 else None
            price_yuan = row[16] if len(row) > 16 else None
            conversion_rate = row[17] if len(row) > 17 else None

            price = int(price_yuan * 100) if price_yuan is not None else None

            if not shop_id or not date_str:
                continue
            try:
                dt = date.fromisoformat(str(date_str))
            except Exception:
                continue
            entry = {
                "date": dt,
                "total": total if total is not None else None,
                "delta": delta if delta is not None else None,
                "want": want if want is not None else None,
                "view": view if view is not None else None,
                "delta_want": delta_want if delta_want is not None else None,
                "delta_view": delta_view if delta_view is not None else None,
                "price": price,
                "title": title if title is not None else None,
                "url": product_url if product_url is not None else None,
                "name": shop_name if shop_name is not None else str(shop_id),
                "shop_url": shop_url,
                "main_image": main_image,
                "images": images_str.split("; ") if images_str else None,
                "description": description,
            }
            logs.setdefault(str(shop_id), []).append(entry)
        elif header == HEADERS_RAW_V2:
            date_str, sid, sname, total, want, view, delta = row[:7]
            title, url, delta_want, delta_view, price = None, None, None, None, None
            if not sid or not date_str:
                continue
            try:
                dt = date.fromisoformat(str(date_str))
            except Exception:
                continue
            entry = {
                "date": dt,
                "total": total if total is not None else None,
                "delta": delta if delta is not None else None,
                "want": want if want is not None else None,
                "view": view if view is not None else None,
                "delta_want": delta_want if delta_want is not None else None,
                "delta_view": delta_view if delta_view is not None else None,
                "price": price,
                "title": title if title is not None else None,
                "url": url if url is not None else None,
                "name": sname if sname is not None else str(sid),
            }
            logs.setdefault(str(sid), []).append(entry)
        elif header == HEADERS_RAW_OLD:
            date_str, sid, sname, total, delta = row[:5]
            title, url, want, view, delta_want, delta_view, price = None, None, None, None, None, None, None
            if not sid or not date_str:
                continue
            try:
                dt = date.fromisoformat(str(date_str))
            except Exception:
                continue
            entry = {
                "date": dt,
                "total": total if total is not None else None,
                "delta": delta if delta is not None else None,
                "want": want if want is not None else None,
                "view": view if view is not None else None,
                "delta_want": delta_want if delta_want is not None else None,
                "delta_view": delta_view if delta_view is not None else None,
                "price": price,
                "title": title if title is not None else None,
                "url": url if url is not None else None,
                "name": sname if sname is not None else str(sid),
            }
            logs.setdefault(str(sid), []).append(entry)
        else:
            # 最旧表头
            date_str, sid, total, delta = row[:4]
            sname, title, url, want, view, delta_want, delta_view, price = None, None, None, None, None, None, None, None
            if not sid or not date_str:
                continue
            try:
                dt = date.fromisoformat(str(date_str))
            except Exception:
                continue
            entry = {
                "date": dt,
                "total": total if total is not None else None,
                "delta": delta if delta is not None else None,
                "want": want if want is not None else None,
                "view": view if view is not None else None,
                "delta_want": delta_want if delta_want is not None else None,
                "delta_view": delta_view if delta_view is not None else None,
                "price": price,
                "title": title if title is not None else None,
                "url": url if url is not None else None,
                "name": sname if sname is not None else str(sid),
            }
            logs.setdefault(str(sid), []).append(entry)

    for sid in logs:
        logs[sid].sort(key=lambda x: x["date"], reverse=True)
    return logs


def _streak_positive_from_logs(entries: List[Dict[str, Optional[str]]], target: date) -> int:
    streak = 0
    for e in entries:
        if e["date"] > target:
            continue
        d = e.get("delta")
        if d is not None and d > 0:
            streak += 1
        else:
            break
    return streak


def _sum_last_n_delta(entries: List[Dict[str, Optional[str]]], target: date, n: int = 7) -> int:
    count = 0
    total = 0
    for e in entries:
        if e["date"] > target:
            continue
        if count >= n:
            break
        d = e.get("delta")
        if d is not None:
            total += d
        count += 1
    return total


def _get_total_on(entries: List[Dict[str, Optional[str]]], target: date) -> Optional[int]:
    for e in entries:
        if e["date"] == target:
            return e.get("total")
    return None


def _get_latest_before(entries: List[Dict[str, Optional[str]]], target: date) -> Optional[int]:
    for e in entries:
        if e["date"] < target:
            return e.get("total")
    return None


def _get_want_on(entries: List[Dict[str, Optional[str]]], target: date) -> Optional[int]:
    for e in entries:
        if e["date"] == target:
            return e.get("want")
    return None


def _get_want_before(entries: List[Dict[str, Optional[str]]], target: date) -> Optional[int]:
    for e in entries:
        if e["date"] < target:
            return e.get("want")
    return None


def _get_view_on(entries: List[Dict[str, Optional[str]]], target: date) -> Optional[int]:
    for e in entries:
        if e["date"] == target:
            return e.get("view")
    return None


def _get_view_before(entries: List[Dict[str, Optional[str]]], target: date) -> Optional[int]:
    for e in entries:
        if e["date"] < target:
            return e.get("view")
    return None


def _get_delta_want_on(entries: List[Dict[str, Optional[str]]], target: date) -> Optional[int]:
    for e in entries:
        if e["date"] == target:
            return e.get("delta_want")
    return None


def _get_delta_view_on(entries: List[Dict[str, Optional[str]]], target: date) -> Optional[int]:
    for e in entries:
        if e["date"] == target:
            return e.get("delta_view")
    return None


def _get_totals_by_dates(entries: List[Dict[str, Optional[str]]], dates: List[date]) -> List[Optional[int]]:
    m = {e["date"]: e.get("total") for e in entries}
    return [m.get(d) for d in dates]


def _calculate_conversion_rate(want: Optional[int], view: Optional[int]) -> Optional[float]:
    """计算转化率（想要数/浏览量 * 100）"""
    if view and view > 0 and want is not None:
        return round(want / view * 100, 2)
    return None


def _calculate_trend_arrow(entries: List[Dict], target: date, days: int = 7) -> str:
    """计算趋势箭头"""
    recent_totals = []
    for i in range(days):
        d = target - timedelta(days=i)
        total = _get_total_on(entries, d)
        if total is not None:
            recent_totals.append(total)

    if len(recent_totals) < 2:
        return "→"

    # 计算简单趋势：最近 vs 最早
    if recent_totals[0] > recent_totals[-1]:
        return "📈"
    elif recent_totals[0] < recent_totals[-1]:
        return "📉"
    else:
        return "→"


def _generate_label(delta: Optional[int], conversion_rate: Optional[float], streak: int) -> str:
    """生成商品标签"""
    labels = []
    if delta and delta >= 10:
        labels.append("🔥爆款")
    if conversion_rate and conversion_rate > 10:
        labels.append("⭐高转化")
    if streak >= 3:
        labels.append("🚀增长中")
    return " ".join(labels) if labels else ""


def _get_product_info(entries: List[Dict]) -> tuple:
    """从日志中获取商品信息"""
    title = None
    url = None
    for e in entries:
        if e.get("title"):
            title = e["title"]
        if e.get("url"):
            url = e["url"]
        if title and url:
            break
    return title, url


def update_views(path: Path = EXCEL_PATH, report_date: Optional[str] = None) -> str:
    """
    Rebuild daily_view and trend_7d based solely on raw_log data.
    - raw_log: 保留、仅追加；若表头坏，新建 raw_log_new* 继续写入。
    - daily_view: 每次重建（使用新格式，包含想要数、浏览量、日增量和转化率）
    - trend_7d: 每次重建
    """
    wb = _ensure_workbook(path)
    logs = _load_raw_logs(wb)

    shop_names = _load_shop_names_from_raw(wb)

    shop_ids = list(logs.keys())
    if not shop_ids:
        wb.save(path)
        return str(path)

    target_date = report_date or date.today().isoformat()
    target_dt = date.fromisoformat(target_date)

    # rebuild daily_view with new format
    if DAILY_SHEET in wb.sheetnames:
        wb.remove(wb[DAILY_SHEET])
    ws_daily = wb.create_sheet(title=DAILY_SHEET)
    ws_daily.append(HEADERS_DAILY_LATEST)

    for sid in shop_ids:
        entries = logs[sid]

        # 总销量相关
        today_total = _get_total_on(entries, target_dt)
        yesterday_total = _get_latest_before(entries, target_dt)
        delta = None
        if today_total is not None and yesterday_total is not None:
            delta = today_total - yesterday_total

        # 想要数相关
        today_want = _get_want_on(entries, target_dt)
        yesterday_want = _get_want_before(entries, target_dt)
        delta_want = _get_delta_want_on(entries, target_dt)

        # 浏览量相关
        today_view = _get_view_on(entries, target_dt)
        yesterday_view = _get_view_before(entries, target_dt)
        delta_view = _get_delta_view_on(entries, target_dt)

        # 价格相关（获取最新价格）
        price_yuan = None
        for e in entries:
            if e.get("price") is not None:
                price_yuan = round(e["price"] / 100, 2)
                break

        # 计算转化率（使用今日的想要数和浏览量）
        conversion_rate = _calculate_conversion_rate(today_want, today_view)

        # 其他指标
        streak = _streak_positive_from_logs(entries, target_dt)
        sum7 = _sum_last_n_delta(entries, target_dt, n=7)

        # 获取商品标题
        name = shop_names.get(str(sid), str(sid))
        title = None
        for e in entries:
            if e.get("title"):
                title = e["title"]
                break

        # 新格式：店铺名, 商品标题, 昨日总销量, 今日总销量, 销量日增,
        #        昨日想要, 今日想要, 想要日增, 昨日浏览, 今日浏览, 浏览日增,
        #        价格(元), 转化率(%), 连续增长天数, 近7天累计
        ws_daily.append([
            name, title,
            yesterday_total, today_total, delta,
            yesterday_want, today_want, delta_want,
            yesterday_view, today_view, delta_view,
            price_yuan, conversion_rate, streak, sum7
        ])

    # 应用样式到 daily_view
    _style_sheet(ws_daily, DAILY_SHEET)

    # Conditional formatting on 销量日增 (E列) - 增强版
    last_row = ws_daily.max_row
    delta_range = f"E2:E{last_row}"

    # 清除旧的条件格式（新工作表不需要清除，这里跳过）
    # ws_daily.conditional_formatting 已经是新工作表的空条件格式列表

    # 正增长：绿色背景 + 加粗
    ws_daily.conditional_formatting.add(
        delta_range,
        CellIsRule(operator="greaterThan", formula=["0"],
                   font=Font(color="006600", bold=True),
                   fill=PatternFill(start_color="E6F4E6", end_color="E6F4E6", fill_type="solid")),
    )
    # 热门商品（增量>=10）：红色背景 + 加粗
    ws_daily.conditional_formatting.add(
        delta_range,
        CellIsRule(operator="greaterThanOrEqual", formula=["10"],
                   font=Font(color="CC0000", bold=True),
                   fill=PatternFill(start_color="FFE6E6", end_color="FFE6E6", fill_type="solid")),
    )
    # 无增长：灰色
    ws_daily.conditional_formatting.add(
        delta_range,
        CellIsRule(operator="equal", formula=["0"],
                   font=Font(color="888888")),
    )
    # 负增长：红色字体
    ws_daily.conditional_formatting.add(
        delta_range,
        CellIsRule(operator="lessThan", formula=["0"],
                   font=Font(color="CC0000", italic=True)),
    )

    # 对转化率列（M列）添加条件格式：高转化率（>10%）显示为绿色
    conversion_range = f"M2:M{last_row}"
    ws_daily.conditional_formatting.add(
        conversion_range,
        CellIsRule(operator="greaterThan", formula=["10"],
                   font=Font(color="008800", bold=True),
                   fill=PatternFill(start_color="E6FFE6", end_color="E6FFE6", fill_type="solid")),
    )
    # 超高转化率（>20%）显示为深绿色
    ws_daily.conditional_formatting.add(
        conversion_range,
        CellIsRule(operator="greaterThan", formula=["20"],
                   font=Font(color="006600", bold=True),
                   fill=PatternFill(start_color="C6F0C6", end_color="C6F0C6", fill_type="solid")),
    )

    # rebuild trend_7d
    if TREND_SHEET in wb.sheetnames:
        wb.remove(wb[TREND_SHEET])
    ws_trend = wb.create_sheet(title=TREND_SHEET)
    ws_trend.append(HEADERS_TREND)

    date_window = [target_dt - timedelta(days=i) for i in range(6, -1, -1)]  # D-6..D0
    for sid in shop_ids:
        entries = logs[sid]
        totals = _get_totals_by_dates(entries, date_window)
        name = shop_names.get(str(sid), str(sid))
        ws_trend.append([name] + totals)

    # 应用样式到 trend_7d
    _style_sheet(ws_trend, TREND_SHEET)

    # rebuild comparison_view (对比视图 - 横向显示多天数据)
    if COMPARISON_SHEET in wb.sheetnames:
        wb.remove(wb[COMPARISON_SHEET])
    ws_comp = wb.create_sheet(title=COMPARISON_SHEET)
    ws_comp.append(HEADERS_COMPARISON_7D)

    # 对比视图显示最近7天的数据
    comparison_days = 7
    date_window = [target_dt - timedelta(days=i) for i in range(comparison_days - 1, -1, -1)]  # D-6..D0

    for sid in shop_ids:
        entries = logs[sid]
        name = shop_names.get(str(sid), str(sid))
        title, url = _get_product_info(entries)

        # 构建每一行的数据
        row_data = [name, title or "", url or ""]

        # 添加每一天的数据：销量、日增、想要、浏览
        for d in date_window:
            # 获取销量
            total = _get_total_on(entries, d)
            # 计算日增
            delta = None
            if total is not None:
                prev = _get_latest_before(entries, d)
                if prev is not None:
                    delta = total - prev
            # 获取想要数
            want = _get_want_on(entries, d)
            # 获取浏览量
            view = _get_view_on(entries, d)

            # 分别添加4列数据
            row_data.append(total if total is not None else "-")
            row_data.append(delta if delta is not None else "-")
            row_data.append(want if want is not None else "-")
            row_data.append(view if view is not None else "-")

        # 计算趋势
        trend = _calculate_trend_arrow(entries, target_dt, comparison_days)
        row_data.append(trend)

        # 计算总增量（7天）
        sum7 = _sum_last_n_delta(entries, target_dt, n=7)
        row_data.append(sum7 if sum7 > 0 else "-")

        # 计算转化率（使用今日数据）
        today_want = _get_want_on(entries, target_dt)
        today_view = _get_view_on(entries, target_dt)
        conversion = _calculate_conversion_rate(today_want, today_view)
        row_data.append(f"{conversion}%" if conversion else "-")

        # 生成标签
        today_delta = None
        today_total = _get_total_on(entries, target_dt)
        yesterday_total = _get_latest_before(entries, target_dt)
        if today_total is not None and yesterday_total is not None:
            today_delta = today_total - yesterday_total
        streak = _streak_positive_from_logs(entries, target_dt)
        label = _generate_label(today_delta, conversion, streak)
        row_data.append(label)

        ws_comp.append(row_data)

    # 应用样式到对比视图
    _style_sheet(ws_comp, COMPARISON_SHEET)

    # 对比视图的条件格式：对日增列添加颜色标记
    last_row = ws_comp.max_row
    # 每天的日增列：第5列开始，每隔4列（E, I, M, Q, U, Y, AC列）
    for day_idx in range(7):
        # 日增列索引：4（起始）+ day_idx * 4 + 1（日增是第2列）
        col_idx = 4 + day_idx * 4 + 1  # E=5, I=9, M=13, Q=17, U=21, Y=25, AC=29
        col_letter = chr(64 + col_idx) if col_idx <= 26 else chr(64 + (col_idx - 1) // 26) + chr(65 + (col_idx - 1) % 26)
        cell_range = f"{col_letter}2:{col_letter}{last_row}"
        ws_comp.conditional_formatting.add(
            cell_range,
            CellIsRule(operator="greaterThan", formula=["0"],
                       font=Font(color="006600", bold=True)),
        )
        ws_comp.conditional_formatting.add(
            cell_range,
            CellIsRule(operator="lessThan", formula=["0"],
                       font=Font(color="CC0000", italic=True)),
        )

    # 对标签列添加特殊格式（最后一列，第35列）
    label_col_idx = 35  # AI列
    label_col_letter = "AI"
    label_range = f"{label_col_letter}2:{label_col_letter}{last_row}"
    ws_comp.conditional_formatting.add(
        label_range,
        CellIsRule(operator="notEqual", formula=["\"\""],
                   font=Font(bold=True, color="FF6600")),
    )

    try:
        wb.save(path)
        return str(path)
    except PermissionError:
        backup = path.with_name("闲鱼数据监控_backup.xlsx")
        wb.save(backup)
        print(f"[WARN] Cannot write {path}, saved to backup {backup}")
        return str(backup)


# Backward-compatible entry point
def update_trend_view(path: Path = EXCEL_PATH) -> str:
    return update_views(path)


if __name__ == "__main__":
    append_daily_log(
        date.today().isoformat(),
        shop_id="shop_demo",
        title="测试商品",
        shop_name="测试店铺",
        product_url="https://example.com",
        total_sales=100,
        want_count=10,
        view_count=1000,
        delta=5,
    )
    update_views()
