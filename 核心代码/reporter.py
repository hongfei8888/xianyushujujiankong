from pathlib import Path
from typing import Dict, List
from datetime import date

import sqlite3

# 获取项目根目录
PROJECT_ROOT = Path(__file__).parent.parent

from .analyzer import analyze_shop
from .db import get_conn


def _fetch_day_metrics(conn: sqlite3.Connection, report_date: str) -> Dict[str, Dict]:
    cursor = conn.execute(
        """
        SELECT shop_id, total_sales, delta, status, raw_text
        FROM daily_shop_metrics
        WHERE date = ?
        """,
        (report_date,),
    )
    return {row["shop_id"]: dict(row) for row in cursor.fetchall()}


def _format_entry(shop_id: str, rec: Dict) -> str:
    total = rec.get("total_sales")
    delta = rec.get("delta")
    status = rec.get("status")
    return f"- {shop_id} | total={total} | delta={delta} | status={status}"


def generate_report(conn: sqlite3.Connection, report_date: str) -> str:
    """
    Generate Markdown daily report under data/reports/YYYY-MM-DD.md.
    Always writes a file, even if data is missing.
    """
    metrics = _fetch_day_metrics(conn, report_date)
    shop_ids = list(metrics.keys())

    # Analyze signals (if no metrics, try all known shops to still output signal placeholders)
    if not shop_ids:
        cursor = conn.execute("SELECT DISTINCT shop_id FROM daily_shop_metrics")
        shop_ids = [row["shop_id"] for row in cursor.fetchall()]

    signals: Dict[str, str] = {}
    for sid in shop_ids:
        signals[sid] = analyze_shop(conn, sid).get("signal", "无")

    categories: Dict[str, List[str]] = {
        "爆发": [],
        "持续": [],
        "稳定": [],
    }

    # Build category lists
    for sid in shop_ids:
        signal = signals.get(sid, "无")
        rec = metrics.get(sid, {"shop_id": sid, "total_sales": None, "delta": None, "status": "missing"})
        if signal in categories:
            categories[signal].append(_format_entry(sid, rec))

    # Abnormal: status not success or missing data
    abnormal = []
    for sid in shop_ids:
        rec = metrics.get(sid)
        if not rec or rec.get("status") != "success":
            abnormal.append(_format_entry(sid, rec or {"shop_id": sid, "total_sales": None, "delta": None, "status": "missing"}))

    # Prepare Markdown
    lines = []
    lines.append(f"# 闲鱼对标雷达日报 - {report_date}")
    lines.append("")
    lines.append("## 🔥 爆发店铺")
    lines.extend(categories["爆发"] or ["- 无"])
    lines.append("")
    lines.append("## 📈 持续出单")
    lines.extend(categories["持续"] or ["- 无"])
    lines.append("")
    lines.append("## 🧱 稳定店铺")
    lines.extend(categories["稳定"] or ["- 无"])
    lines.append("")
    lines.append("## ⚠️ 异常店铺")
    lines.extend(abnormal or ["- 无"])
    lines.append("")

    report_dir = PROJECT_ROOT / "data/reports"
    report_dir.mkdir(parents=True, exist_ok=True)
    report_path = report_dir / f"{report_date}.md"
    report_path.write_text("\n".join(lines), encoding="utf-8")
    return str(report_path)


if __name__ == "__main__":
    conn = get_conn()
    today_str = date.today().isoformat()
    path = generate_report(conn, today_str)
    print(f"report generated: {path}")
