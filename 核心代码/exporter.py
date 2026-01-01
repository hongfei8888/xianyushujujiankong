import json
import sqlite3
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import parse_qs, urlparse

import yaml

# 获取项目根目录
PROJECT_ROOT = Path(__file__).parent.parent

from .analyzer import analyze_shop
from .db import get_conn


def _derive_shop_id(shop: Dict[str, Any]) -> str:
    url = shop.get("url") or ""
    qs = parse_qs(urlparse(url).query)
    for key in ("userId", "id"):
        if qs.get(key):
            return qs[key][0]
    return shop.get("name") or "shop"


def _load_shop_names(config_path: Path = None) -> Dict[str, str]:
    if config_path is None:
        config_path = PROJECT_ROOT / "config.yaml"
    if not config_path.exists():
        return {}
    with config_path.open("r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    names: Dict[str, str] = {}
    for shop in cfg.get("shops") or []:
        sid = _derive_shop_id(shop)
        names[sid] = shop.get("name") or sid
    return names


def _fetch_latest(conn: sqlite3.Connection, shop_id: str) -> Dict[str, Any]:
    cur = conn.execute(
        """
        SELECT shop_id, date, total_sales, delta, status, raw_text
        FROM daily_shop_metrics
        WHERE shop_id = ?
        ORDER BY date DESC
        LIMIT 1
        """,
        (shop_id,),
    )
    row = cur.fetchone()
    return dict(row) if row else {"shop_id": shop_id, "total_sales": None, "delta": None}


def _fetch_history(conn: sqlite3.Connection, shop_id: str, days: int = 7) -> List[Dict[str, Any]]:
    cur = conn.execute(
        """
        SELECT date, total_sales, delta FROM daily_shop_metrics
        WHERE shop_id = ?
        ORDER BY date DESC
        LIMIT ?
        """,
        (shop_id, days),
    )
    rows = cur.fetchall()
    history: List[Dict[str, Any]] = []
    for row in reversed(rows):  # chronological order
        history.append({"date": row["date"], "total": row["total_sales"], "delta": row["delta"]})
    return history


def export_dashboard(
    conn: sqlite3.Connection,
    config_path: Path = None,
    output_path: Path = None,
) -> str:
    """
    Export analysis results to JSON for frontend use.
    Schema:
    {
      "date": "YYYY-MM-DD",
      "updated_at": "HH:MM:SS",
      "shops": [
        {
          "shop_id": "...",
          "shop_name": "...",
          "total_sales": int | None,
          "delta": int | None,
          "signal": "...",
          "consecutive_days": int,
          "sum_7d": int,
          "status": "success|...",
          "history": [ {"date":..., "total":..., "delta":...}, ... up to 7 days ]
        }
      ]
    }
    """
    if config_path is None:
        config_path = PROJECT_ROOT / "config.yaml"
    if output_path is None:
        output_path = PROJECT_ROOT / "data/dashboard.json"

    shop_names = _load_shop_names(config_path)
    cur = conn.execute("SELECT DISTINCT shop_id FROM daily_shop_metrics")
    shop_ids = [row[0] for row in cur.fetchall()]

    shops_payload: List[Dict[str, Any]] = []
    for sid in shop_ids:
        latest = _fetch_latest(conn, sid)
        signal_info = analyze_shop(conn, sid)
        signal = signal_info.get("signal", "无")
        history = _fetch_history(conn, sid, days=7)

        consecutive_days = 0
        for entry in reversed(history):
            d = entry.get("delta")
            if d is not None and d > 0:
                consecutive_days += 1
            else:
                break

        sum_7d = 0
        for entry in history[-7:]:
            d = entry.get("delta")
            if d is not None:
                sum_7d += d

        shops_payload.append(
            {
                "shop_id": sid,
                "shop_name": shop_names.get(str(sid), str(sid)),
                "total_sales": latest.get("total_sales"),
                "delta": latest.get("delta"),
                "signal": signal,
                "consecutive_days": consecutive_days,
                "sum_7d": sum_7d,
                "history": history,
                "status": latest.get("status"),
            }
        )

    payload = {
        "date": date.today().isoformat(),
        "updated_at": datetime.now().strftime("%H:%M:%S"),
        "shops": shops_payload,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(output_path)


if __name__ == "__main__":
    conn = get_conn()
    path = export_dashboard(conn)
    print(f"dashboard exported: {path}")
