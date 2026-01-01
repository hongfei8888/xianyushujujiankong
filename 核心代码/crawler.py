from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from playwright.async_api import BrowserContext, Page, Playwright, async_playwright


class Crawler:
    """Playwright crawler with persistent login support."""

    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.playwright: Optional[Playwright] = None
        self.context: Optional[BrowserContext] = None

    async def start(self) -> Optional[str]:
        """Launch persistent browser context. Returns error message on failure."""
        browser_cfg = self.config.get("browser", {})
        headless = bool(browser_cfg.get("headless", False))
        default_timeout_ms = int(browser_cfg.get("default_timeout_ms", 15000))
        user_data_dir = Path(browser_cfg.get("user_data_dir", "data/chromium_profile")).expanduser()
        user_data_dir.mkdir(parents=True, exist_ok=True)

        try:
            self.playwright = await async_playwright().start()
            self.context = await self.playwright.chromium.launch_persistent_context(
                user_data_dir=str(user_data_dir),
                headless=headless,
            )
            self.context.set_default_timeout(default_timeout_ms)
            return None
        except Exception as exc:  # pragma: no cover - runtime safeguard
            return f"Failed to start browser: {exc}"

    async def open_page(self, url: str) -> Tuple[Optional[Page], Optional[str]]:
        """Open a new page to the given URL. Returns (Page | None, error | None)."""
        if not self.context:
            return None, "Browser not started. Call start() first."

        try:
            page = await self.context.new_page()
            # 只等待 DOM 加载完成，不等待图片、样式等资源，大幅提升速度
            await page.goto(url, wait_until="domcontentloaded", timeout=10000)
            return page, None
        except Exception as exc:  # pragma: no cover - runtime safeguard
            return None, f"Failed to open page {url}: {exc}"

    async def close(self) -> Optional[str]:
        """Close browser context and Playwright. Returns error message on failure."""
        try:
            if self.context:
                await self.context.close()
            if self.playwright:
                await self.playwright.stop()
            return None
        except Exception as exc:  # pragma: no cover - runtime safeguard
            return f"Failed to close browser: {exc}"
        finally:
            self.context = None
            self.playwright = None
