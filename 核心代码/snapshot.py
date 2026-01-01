import re
from datetime import datetime
from pathlib import Path
from typing import Optional

from playwright.async_api import Page

# 获取项目根目录
PROJECT_ROOT = Path(__file__).parent.parent


async def save_snapshot(page: Page, shop_id: str) -> Optional[str]:
    """
    Save page HTML to data/snapshots with file name containing shop_id + timestamp.
    Returns the file path string or None on failure (never raises).
    """
    snapshot_dir = PROJECT_ROOT / "data/snapshots"
    snapshot_dir.mkdir(parents=True, exist_ok=True)

    safe_id = re.sub(r"[^A-Za-z0-9_-]", "_", shop_id or "unknown")
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = snapshot_dir / f"{safe_id}_{timestamp}.html"

    try:
        html = await page.content()
        path.write_text(html, encoding="utf-8")
        return str(path)
    except Exception as exc:  # pragma: no cover - runtime safeguard
        try:
            path.write_text(f"Failed to capture snapshot: {exc}", encoding="utf-8")
        except Exception:
            pass
        return None
