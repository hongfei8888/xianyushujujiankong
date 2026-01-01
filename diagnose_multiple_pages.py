"""诊断多个页面，找出总销量采集失败的原因"""
import asyncio
import sys
import io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

from playwright.async_api import async_playwright

# 多个测试链接
TEST_URLS = [
    "https://www.goofish.com/item?spm=a21ybx.search.searchFeedList.2.a2f87ff5C0Z4S2&id=991275052178&categoryId=201453616",
    "https://www.goofish.com/item?id=865724475808",
    "https://www.goofish.com/item?id=7654321",
]

async def diagnose_url(url):
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        )
        page = await context.new_page()

        try:
            await page.goto(url, wait_until="networkidle", timeout=20000)
            await asyncio.sleep(2)

            # 获取页面标题
            title = await page.title()
            print(f"\n{'='*60}")
            print(f"页面: {title[:50]}")
            print(f"URL: {url}")
            print(f"{'='*60}")

            # 测试当前策略1
            js_strategy1 = """
            () => {
                const allElems = document.querySelectorAll('*');
                let bestMatch = null;
                let bestLength = 999999;
                let candidates = [];

                for (const elem of allElems) {
                    const text = elem.textContent || '';
                    if (text.includes('卖出') && text.includes('件')) {
                        const rect = elem.getBoundingClientRect();
                        if (rect.top > 0 && rect.top < 1500) {
                            if (text.length < 200) {
                                const match = text.match(/卖出\\s*(\\d+)\\s*件/);
                                if (match) {
                                    candidates.push({
                                        sales: match[1],
                                        text: text.trim(),
                                        position: rect.top,
                                        length: text.length
                                    });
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
                return { bestMatch, candidates };
            }
            """

            result = await page.evaluate(js_strategy1)

            print(f"\n策略1 (当前):")
            if result['bestMatch']:
                print(f"  ✓ 成功: sales={result['bestMatch']['sales']}")
                print(f"    文本: {result['bestMatch']['text'][:60]}")
                print(f"    位置: {result['bestMatch']['position']}px")
            else:
                print(f"  ✗ 失败: 未找到匹配")

            if result['candidates']:
                print(f"  候选数量: {len(result['candidates'])}")

            # 测试宽松版策略
            js_relaxed = """
            () => {
                const allElems = document.querySelectorAll('*');
                let candidates = [];

                for (const elem of allElems) {
                    const text = elem.textContent || '';
                    if (text.includes('卖出') && text.includes('件')) {
                        const rect = elem.getBoundingClientRect();
                        if (rect.top > 0 && rect.top < 2000) {
                            if (text.length < 500) {
                                const match = text.match(/卖出\\s*(\\d+)\\s*件/);
                                if (match) {
                                    candidates.push({
                                        sales: match[1],
                                        text: text.trim(),
                                        position: rect.top,
                                        length: text.length
                                    });
                                }
                            }
                        }
                    }
                }
                candidates.sort((a, b) => a.length - b.length);
                return { candidates: candidates.slice(0, 5) };
            }
            """

            relaxed = await page.evaluate(js_relaxed)
            print(f"\n宽松策略 (位置<2000px, 长度<500):")
            if relaxed['candidates']:
                print(f"  找到 {len(relaxed['candidates'])} 个候选:")
                for c in relaxed['candidates']:
                    print(f"    len={c['length']}, pos={c['position']}px, sales={c['sales']}, text='{c['text'][:50]}'")
            else:
                print(f"  ✗ 未找到任何匹配")

            # 检查是否有"卖出"文本
            js_check = """
            () => {
                const allElems = document.querySelectorAll('*');
                let sellTexts = [];

                for (const elem of allElems) {
                    const text = elem.textContent || '';
                    if (text.includes('卖出')) {
                        const rect = elem.getBoundingClientRect();
                        if (rect.top > 0 && rect.top < 2000 && text.length < 300) {
                            sellTexts.push({
                                text: text.trim(),
                                position: rect.top,
                                length: text.length,
                                hasJian: text.includes('件')
                            });
                        }
                    }
                }
                sellTexts.sort((a, b) => a.length - b.length);
                return sellTexts.slice(0, 5);
            }
            """

            sell_texts = await page.evaluate(js_check)
            print(f"\n包含'卖出'的文本 (最短5个):")
            if sell_texts:
                for s in sell_texts:
                    has_jian = "✓" if s['hasJian'] else "✗"
                    print(f"  [{has_jian}] len={s['length']}, pos={s['position']}px, text='{s['text'][:50]}'")
            else:
                print(f"  ✗ 未找到包含'卖出'的文本")

        except Exception as e:
            print(f"  错误: {e}")
        finally:
            await browser.close()

async def main():
    for url in TEST_URLS:
        await diagnose_url(url)
        await asyncio.sleep(1)

    print("\n" + "="*60)
    print("诊断完成")
    print("="*60)

if __name__ == "__main__":
    asyncio.run(main())
