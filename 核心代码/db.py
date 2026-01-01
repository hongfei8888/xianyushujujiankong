import sqlite3
from pathlib import Path
from typing import Any, Dict, Optional

# 获取项目根目录
PROJECT_ROOT = Path(__file__).parent.parent

DB_PATH = PROJECT_ROOT / "data/xianyu_radar.db"


# 最新表结构
SCHEMA_SQL_LATEST = """
CREATE TABLE IF NOT EXISTS daily_shop_metrics (
    shop_id TEXT NOT NULL,
    date TEXT NOT NULL,
    title TEXT,
    shop_name TEXT,
    product_url TEXT,
    total_sales INTEGER,
    delta INTEGER,
    want_count INTEGER,
    view_count INTEGER,
    delta_want INTEGER,
    delta_view INTEGER,
    price INTEGER,
    status TEXT,
    title_raw TEXT,
    shop_raw TEXT,
    sales_raw TEXT,
    want_raw TEXT,
    view_raw TEXT,
    price_raw TEXT,
    PRIMARY KEY (shop_id, date)
);
"""


def get_conn(db_path: Path = DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row

    # 检查表是否存在，如果存在则尝试迁移
    cursor = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='daily_shop_metrics'")
    table_exists = cursor.fetchone() is not None

    with conn:
        if table_exists:
            # 检查是否有新列，自动迁移
            cursor = conn.execute("PRAGMA table_info(daily_shop_metrics)")
            columns = [row[1] for row in cursor.fetchall()]

            # 添加新列（如果不存在）
            if "title" not in columns:
                conn.execute("ALTER TABLE daily_shop_metrics ADD COLUMN title TEXT")
            if "shop_name" not in columns:
                conn.execute("ALTER TABLE daily_shop_metrics ADD COLUMN shop_name TEXT")
            if "product_url" not in columns:
                conn.execute("ALTER TABLE daily_shop_metrics ADD COLUMN product_url TEXT")
            if "want_count" not in columns:
                conn.execute("ALTER TABLE daily_shop_metrics ADD COLUMN want_count INTEGER")
            if "view_count" not in columns:
                conn.execute("ALTER TABLE daily_shop_metrics ADD COLUMN view_count INTEGER")
            if "delta_want" not in columns:
                conn.execute("ALTER TABLE daily_shop_metrics ADD COLUMN delta_want INTEGER")
            if "delta_view" not in columns:
                conn.execute("ALTER TABLE daily_shop_metrics ADD COLUMN delta_view INTEGER")
            if "price" not in columns:
                conn.execute("ALTER TABLE daily_shop_metrics ADD COLUMN price INTEGER")
            if "title_raw" not in columns:
                conn.execute("ALTER TABLE daily_shop_metrics ADD COLUMN title_raw TEXT")
            if "shop_raw" not in columns:
                conn.execute("ALTER TABLE daily_shop_metrics ADD COLUMN shop_raw TEXT")
            if "sales_raw" not in columns:
                conn.execute("ALTER TABLE daily_shop_metrics ADD COLUMN sales_raw TEXT")
            if "want_raw" not in columns:
                conn.execute("ALTER TABLE daily_shop_metrics ADD COLUMN want_raw TEXT")
            if "view_raw" not in columns:
                conn.execute("ALTER TABLE daily_shop_metrics ADD COLUMN view_raw TEXT")
            if "price_raw" not in columns:
                conn.execute("ALTER TABLE daily_shop_metrics ADD COLUMN price_raw TEXT")
        else:
            # 创建新表
            conn.executescript(SCHEMA_SQL_LATEST)

    return conn


def get_yesterday_total(
    conn: sqlite3.Connection, shop_id: str, date: str
) -> Optional[int]:
    cursor = conn.execute(
        """
        SELECT total_sales FROM daily_shop_metrics
        WHERE shop_id = ? AND date < ?
        ORDER BY date DESC
        LIMIT 1
        """,
        (shop_id, date),
    )
    row = cursor.fetchone()
    return row["total_sales"] if row else None


def get_yesterday_want(
    conn: sqlite3.Connection, shop_id: str, date: str
) -> Optional[int]:
    cursor = conn.execute(
        """
        SELECT want_count FROM daily_shop_metrics
        WHERE shop_id = ? AND date < ?
        ORDER BY date DESC
        LIMIT 1
        """,
        (shop_id, date),
    )
    row = cursor.fetchone()
    return row["want_count"] if row and row["want_count"] is not None else None


def get_yesterday_view(
    conn: sqlite3.Connection, shop_id: str, date: str
) -> Optional[int]:
    cursor = conn.execute(
        """
        SELECT view_count FROM daily_shop_metrics
        WHERE shop_id = ? AND date < ?
        ORDER BY date DESC
        LIMIT 1
        """,
        (shop_id, date),
    )
    row = cursor.fetchone()
    return row["view_count"] if row and row["view_count"] is not None else None


def upsert_daily_metric(
    conn: sqlite3.Connection,
    shop_id: str,
    date: str,
    total_sales: Optional[int] = None,
    want_count: Optional[int] = None,
    view_count: Optional[int] = None,
    price: Optional[int] = None,
    title: Optional[str] = None,
    shop_name: Optional[str] = None,
    product_url: Optional[str] = None,
    status: str = "unknown",
    title_raw: Optional[str] = None,
    shop_raw: Optional[str] = None,
    sales_raw: Optional[str] = None,
    want_raw: Optional[str] = None,
    view_raw: Optional[str] = None,
    price_raw: Optional[str] = None,
    shop_url: Optional[str] = None,
    main_image: Optional[str] = None,
    images: Optional[str] = None,
    description: Optional[str] = None,
    product_id: Optional[str] = None,  # 新增商品ID参数
) -> Dict[str, Any]:
    """
    Insert daily metric; compute delta vs yesterday if available.
    Enforces 1 record per (shop_id, date). First day delta = NULL.
    Returns stored record.
    """
    prev_total = get_yesterday_total(conn, shop_id, date)
    delta: Optional[int] = None
    if prev_total is not None and total_sales is not None:
        delta = total_sales - prev_total

    # 计算想要数和浏览量的日增量
    prev_want = get_yesterday_want(conn, shop_id, date)
    delta_want: Optional[int] = None
    if prev_want is not None and want_count is not None:
        delta_want = want_count - prev_want

    prev_view = get_yesterday_view(conn, shop_id, date)
    delta_view: Optional[int] = None
    if prev_view is not None and view_count is not None:
        delta_view = view_count - prev_view

    with conn:
        # 动态构建 SQL（兼容旧版本）
        cursor = conn.execute("PRAGMA table_info(daily_shop_metrics)")
        columns = [row[1] for row in cursor.fetchall()]

        # 确定要插入的列
        insert_cols = ["shop_id", "date", "status"]
        insert_vals = [shop_id, date, status]
        update_cols = ["status=excluded.status"]

        if "title" in columns:
            insert_cols.append("title")
            insert_vals.append(title)
            update_cols.append("title=excluded.title")
        if "shop_name" in columns:
            insert_cols.append("shop_name")
            insert_vals.append(shop_name)
            update_cols.append("shop_name=excluded.shop_name")
        if "product_url" in columns:
            insert_cols.append("product_url")
            insert_vals.append(product_url)
            update_cols.append("product_url=excluded.product_url")
        if "total_sales" in columns:
            insert_cols.append("total_sales")
            insert_vals.append(total_sales)
            update_cols.append("total_sales=excluded.total_sales")
        if "delta" in columns:
            insert_cols.append("delta")
            insert_vals.append(delta)
            update_cols.append("delta=excluded.delta")
        if "want_count" in columns:
            insert_cols.append("want_count")
            insert_vals.append(want_count)
            update_cols.append("want_count=excluded.want_count")
        if "view_count" in columns:
            insert_cols.append("view_count")
            insert_vals.append(view_count)
            update_cols.append("view_count=excluded.view_count")
        if "delta_want" in columns:
            insert_cols.append("delta_want")
            insert_vals.append(delta_want)
            update_cols.append("delta_want=excluded.delta_want")
        if "delta_view" in columns:
            insert_cols.append("delta_view")
            insert_vals.append(delta_view)
            update_cols.append("delta_view=excluded.delta_view")
        if "price" in columns:
            insert_cols.append("price")
            insert_vals.append(price)
            update_cols.append("price=excluded.price")
        if "title_raw" in columns:
            insert_cols.append("title_raw")
            insert_vals.append(title_raw)
            update_cols.append("title_raw=excluded.title_raw")
        if "shop_raw" in columns:
            insert_cols.append("shop_raw")
            insert_vals.append(shop_raw)
            update_cols.append("shop_raw=excluded.shop_raw")
        if "sales_raw" in columns:
            insert_cols.append("sales_raw")
            insert_vals.append(sales_raw)
            update_cols.append("sales_raw=excluded.sales_raw")
        if "want_raw" in columns:
            insert_cols.append("want_raw")
            insert_vals.append(want_raw)
            update_cols.append("want_raw=excluded.want_raw")
        if "view_raw" in columns:
            insert_cols.append("view_raw")
            insert_vals.append(view_raw)
            update_cols.append("view_raw=excluded.view_raw")
        if "price_raw" in columns:
            insert_cols.append("price_raw")
            insert_vals.append(price_raw)
            update_cols.append("price_raw=excluded.price_raw")
        if "shop_url" in columns:
            insert_cols.append("shop_url")
            insert_vals.append(shop_url)
            update_cols.append("shop_url=excluded.shop_url")
        if "main_image" in columns:
            insert_cols.append("main_image")
            insert_vals.append(main_image)
            update_cols.append("main_image=excluded.main_image")
        if "images" in columns:
            # images 是一个列表，需要转换为 JSON 字符串存储
            import json
            images_json = json.dumps(images) if images else None
            insert_cols.append("images")
            insert_vals.append(images_json)
            update_cols.append("images=excluded.images")
        if "description" in columns:
            insert_cols.append("description")
            insert_vals.append(description)
            update_cols.append("description=excluded.description")
        if "product_id" in columns:
            insert_cols.append("product_id")
            insert_vals.append(product_id)
            update_cols.append("product_id=excluded.product_id")

        placeholders = ",".join(["?" for _ in insert_cols])
        col_names = ",".join(insert_cols)
        update_clause = ",".join(update_cols)

        sql = f"""
            INSERT INTO daily_shop_metrics ({col_names})
            VALUES ({placeholders})
            ON CONFLICT(shop_id, date) DO UPDATE SET
                {update_clause}
        """
        conn.execute(sql, insert_vals)

    return {
        "shop_id": shop_id,
        "date": date,
        "title": title,
        "shop_name": shop_name,
        "product_url": product_url,
        "total_sales": total_sales,
        "want_count": want_count,
        "view_count": view_count,
        "price": price,
        "delta": delta,
        "delta_want": delta_want,
        "delta_view": delta_view,
        "status": status,
        "prev_total": prev_total,
    }


def get_latest(conn: sqlite3.Connection, shop_id: str) -> Optional[Dict[str, Any]]:
    cursor = conn.execute(
        """
        SELECT * FROM daily_shop_metrics
        WHERE shop_id = ?
        ORDER BY date DESC
        LIMIT 1
        """,
        (shop_id,),
    )
    row = cursor.fetchone()
    if not row:
        return None
    return dict(row)
