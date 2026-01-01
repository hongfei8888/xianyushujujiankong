"""诊断脚本：专门分析总销量解析"""
import asyncio
import sys
import io
from playwright.async_api import async_playwright, Page
import re

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

TEST_URL = "https://www.goofish.com/item?spm=a21ybx.search.searchFeedList.2.a2f87ff5C0Z4S2&id=991275052178&categoryId=201453616"

async def test_strategies():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        )
        page = await context.new_page()

        print("访问页面...")
        await page.goto(TEST_URL, wait_until="networkidle", timeout=30000)
        await asyncio.sleep(3)

        # 测试策略1: div[class], span[class]
        print("\n" + "="*60)
        print("策略1: 查找 div[class], span[class] 且包含'来闲鱼'和'卖出'")
        print("="*60)

        js_s1 = """
        () => {
            const allDivs = document.querySelectorAll('div[class], span[class]');
            let results = [];
            for (const elem of allDivs) {
                const text = elem.textContent || '';
                if (text.includes('来闲鱼') && text.includes('卖出')) {
                    const match = text.match(/卖出\\s*(\\d+)\\s*件/);
                    if (match) {
                        results.push({
                            sales: match[1],
                            text: text.trim(),
                            className: elem.className,
                            tagName: elem.tagName
                        });
                    }
                }
            }
            return results;
        }
        """
        results_s1 = await page.evaluate(js_s1)
        if results_s1:
            print(f"策略1找到 {len(results_s1)} 个匹配:")
            for r in results_s1[:3]:
                print(f"  sales={r['sales']}, text='{r['text'][:80]}...'")
        else:
            print("策略1: 未找到匹配")

        # 测试策略1修改版: 所有元素
        print("\n" + "="*60)
        print("策略1修改版: 查找所有元素包含'来闲鱼'和'卖出'")
        print("="*60)

        js_s1b = """
        () => {
            const allElems = document.querySelectorAll('*');
            let results = [];
            for (const elem of allElems) {
                const text = elem.textContent || '';
                if (text.includes('来闲鱼') && text.includes('卖出')) {
                    const match = text.match(/卖出\\s*(\\d+)\\s*件/);
                    if (match) {
                        results.push({
                            sales: match[1],
                            text: text.trim(),
                            className: elem.className,
                            tagName: elem.tagName
                        });
                    }
                }
            }
            return results;
        }
        """
        results_s1b = await page.evaluate(js_s1b)
        if results_s1b:
            print(f"策略1修改版找到 {len(results_s1b)} 个匹配:")
            for r in results_s1b[:3]:
                print(f"  sales={r['sales']}, text='{r['text'][:80]}...'")
        else:
            print("策略1修改版: 未找到匹配")

        # 测试策略2: div, span 按文本长度排序
        print("\n" + "="*60)
        print("策略2: div, span 包含'卖出'和'件'，选文本最短的")
        print("="*60)

        js_s2 = """
        () => {
            const allDivs = document.querySelectorAll('div, span');
            let candidates = [];

            for (const elem of allDivs) {
                const text = elem.textContent || '';
                if (text.includes('卖出') && text.includes('件')) {
                    const rect = elem.getBoundingClientRect();
                    if (rect.top > 0 && rect.top < 1200) {
                        if (text.length < 500) {
                            const match = text.match(/卖出\\s*(\\d+)\\s*件/);
                            if (match) {
                                candidates.push({
                                    sales: match[1],
                                    text: text.trim(),
                                    position: rect.top,
                                    length: text.length,
                                    tagName: elem.tagName
                                });
                            }
                        }
                    }
                }
            }

            // 按文本长度排序
            candidates.sort((a, b) => a.length - b.length);
            return candidates.slice(0, 5);
        }
        """
        results_s2 = await page.evaluate(js_s2)
        if results_s2:
            print(f"策略2找到 {len(results_s2)} 个候选（按长度排序）:")
            for r in results_s2:
                print(f"  len={r['length']}, pos={r['position']}px, sales={r['sales']}, text='{r['text']}'")
        else:
            print("策略2: 未找到匹配")

        # 测试策略2修改版: 所有元素
        print("\n" + "="*60)
        print("策略2修改版: 所有元素包含'卖出'和'件'，选文本最短的")
        print("="*60)

        js_s2b = """
        () => {
            const allElems = document.querySelectorAll('*');
            let candidates = [];

            for (const elem of allElems) {
                const text = elem.textContent || '';
                if (text.includes('卖出') && text.includes('件')) {
                    const rect = elem.getBoundingClientRect();
                    if (rect.top > 0 && rect.top < 1200) {
                        if (text.length < 200) {
                            const match = text.match(/卖出\\s*(\\d+)\\s*件/);
                            if (match) {
                                candidates.push({
                                    sales: match[1],
                                    text: text.trim(),
                                    position: rect.top,
                                    length: text.length,
                                    tagName: elem.tagName
                                });
                            }
                        }
                    }
                }
            }

            candidates.sort((a, b) => a.length - b.length);
            return candidates.slice(0, 5);
        }
        """
        results_s2b = await page.evaluate(js_s2b)
        if results_s2b:
            print(f"策略2修改版找到 {len(results_s2b)} 个候选（按长度排序）:")
            for r in results_s2b:
                print(f"  len={r['length']}, pos={r['position']}px, sales={r['sales']}, text='{r['text']}'")
        else:
            print("策略2修改版: 未找到匹配")

        print("\n诊断完成！")
        await asyncio.sleep(2)
        await browser.close()

if __name__ == "__main__":
    asyncio.run(test_strategies())
