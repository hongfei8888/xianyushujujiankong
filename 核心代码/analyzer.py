from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple

import sqlite3

from .db import get_conn


def _fetch_recent(
    conn: sqlite3.Connection, shop_id: str, days: int = 8
) -> List[Dict[str, Any]]:
    """
    Fetch recent records (ordered desc by date). Default 8 days to include today + past 7.
    """
    cursor = conn.execute(
        """
        SELECT shop_id, date, total_sales, delta, status, raw_text
        FROM daily_shop_metrics
        WHERE shop_id = ?
        ORDER BY date DESC
        LIMIT ?
        """,
        (shop_id, days),
    )
    return [dict(row) for row in cursor.fetchall()]


def _mean_positive(values: List[int]) -> Optional[float]:
    positives = [v for v in values if v is not None]
    if not positives:
        return None
    return sum(positives) / len(positives)


def analyze_shop(conn: sqlite3.Connection, shop_id: str) -> Dict[str, str]:
    """
    Analyze signals for a shop based on recent deltas.
    Signals:
    - 爆发: today delta >= past 7-day mean * 3
    - 持续: last >=3 days delta > 0
    - 稳定: past 7 days >=5 days delta > 0
    Fallback: signal='无' if data insufficient.
    """
    records = _fetch_recent(conn, shop_id, days=8)
    if not records:
        return {"shop_id": shop_id, "signal": "无"}

    # Assume records[0] is latest (today or most recent run)
    today_delta = records[0].get("delta")
    past_records = records[1:8]

    past_deltas = [r.get("delta") for r in past_records if r.get("delta") is not None]
    past_mean = _mean_positive(past_deltas)

    # 爆发判断
    burst = (
        today_delta is not None
        and past_mean is not None
        and past_mean > 0
        and today_delta >= past_mean * 3
    )

    # 持续：连续 >=3 天 delta > 0（含今天开始向后）
    streak = 0
    for r in records:
        d = r.get("delta")
        if d is not None and d > 0:
            streak += 1
        else:
            break
    sustained = streak >= 3

    # 稳定：近 7 天 >=5 天 delta > 0（不含今天？规则含近 7 天，这里含今天在内最多 7 条）
    window7 = records[:7]
    positives7 = sum(1 for r in window7 if r.get("delta") is not None and r.get("delta") > 0)
    stable = positives7 >= 5

    if burst:
        signal = "爆发"
    elif sustained:
        signal = "持续"
    elif stable:
        signal = "稳定"
    else:
        signal = "无"

    return {"shop_id": shop_id, "signal": signal}


def analyze_all(conn: sqlite3.Connection) -> List[Dict[str, str]]:
    cursor = conn.execute("SELECT DISTINCT shop_id FROM daily_shop_metrics")
    shops = [row["shop_id"] for row in cursor.fetchall()]
    return [analyze_shop(conn, sid) for sid in shops]


if __name__ == "__main__":
    conn = get_conn()
    results = analyze_all(conn)
    for r in results:
        print(r)
