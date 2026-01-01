"""测试 parse_total_sales 修改后的效果"""
import asyncio
import sys
import io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

from playwright.async_api import async_playwright

TEST_URL = "https://www.goofish.com/item?spm=a21ybx.search.searchFeedList.2.a2f87ff5C0Z4S2&id=991275052178&categoryId=201453616"

async def test_parse_total_sales():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        )
        page = await context.new_page()

        print("访问页面...")
        await page.goto(TEST_URL, wait_until="networkidle", timeout=30000)
        await asyncio.sleep(3)

        # 测试修改后的策略1
        print("\n" + "="*60)
        print("测试修改后的策略1")
        print("="*60)

        js_code = """
        () => {
            const allElems = document.querySelectorAll('*');
            let bestMatch = null;
            let bestLength = 999999;

            for (const elem of allElems) {
                const text = elem.textContent || '';
                if (text.includes('卖出') && text.includes('件')) {
                    const rect = elem.getBoundingClientRect();
                    if (rect.top > 0 && rect.top < 1500) {
                        if (text.length < 200) {
                            const match = text.match(/卖出\\s*(\\d+)\\s*件/);
                            if (match) {
                                if (!bestMatch || text.length < bestLength) {
                                    bestMatch = {
                                        sales: match[1],
                                        text: text.trim(),
                                        position: rect.top,
                                        length: text.length
                                    };
                                    bestLength = text.length;
                                }
                            }
                        }
                    }
                }
            }
            return bestMatch;
        }
        """

        result = await page.evaluate(js_code)
        if result:
            print(f"✓ 成功获取销量: {result['sales']}")
            print(f"  文本: {result['text']}")
            print(f"  位置: {result['position']}px")
            print(f"  长度: {result['length']}")
        else:
            print("✗ 未找到销量数据")

        print("\n按回车关闭浏览器...")
        input()
        await browser.close()

if __name__ == "__main__":
    asyncio.run(test_parse_total_sales())
