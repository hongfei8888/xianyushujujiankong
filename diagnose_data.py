"""诊断脚本：分析浏览量和总销量在页面中的实际位置"""
import asyncio
import sys
import io
from playwright.async_api import async_playwright, Page
import re

# 设置标准输出编码为UTF-8
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

# 测试链接
TEST_URL = "https://www.goofish.com/item?spm=a21ybx.search.searchFeedList.2.a2f87ff5C0Z4S2&id=991275052178&categoryId=201453616"

async def analyze_page():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        )
        page = await context.new_page()

        print("正在访问页面...")
        await page.goto(TEST_URL, wait_until="networkidle", timeout=30000)
        await asyncio.sleep(3)

        # 1. 分析浏览量元素
        print("\n" + "="*60)
        print("分析浏览量元素")
        print("="*60)

        js_view = """
        () => {
            const results = [];
            const allElems = document.querySelectorAll('*');

            for (const elem of allElems) {
                const text = (elem.textContent || '').trim();
                // 查找所有包含"浏览"的短文本
                if (text.includes('浏览') && text.length < 50) {
                    const rect = elem.getBoundingClientRect();
                    if (rect.top > 0 && rect.top < 1500) {
                        results.push({
                            text: text,
                            top: rect.top,
                            tagName: elem.tagName,
                            className: elem.className
                        });
                    }
                }
            }

            // 按位置排序
            results.sort((a, b) => a.top - b.top);
            return results.slice(0, 20);  // 只返回前20个
        }
        """

        view_results = await page.evaluate(js_view)
        print(f"\n找到 {len(view_results)} 个包含'浏览'的元素:")
        for i, r in enumerate(view_results):
            print(f"  [{i}] top={r['top']}px | text='{r['text']}' | tag={r['tagName']}")

        # 2. 分析想要数元素
        print("\n" + "="*60)
        print("分析想要数元素")
        print("="*60)

        js_want = """
        () => {
            const results = [];
            const allElems = document.querySelectorAll('*');

            for (const elem of allElems) {
                const text = (elem.textContent || '').trim();
                // 查找所有包含"人想要"的短文本
                if (text.includes('人想要') && text.length < 50) {
                    const rect = elem.getBoundingClientRect();
                    if (rect.top > 0 && rect.top < 1500) {
                        results.push({
                            text: text,
                            top: rect.top,
                            tagName: elem.tagName,
                            className: elem.className
                        });
                    }
                }
            }

            results.sort((a, b) => a.top - b.top);
            return results.slice(0, 10);
        }
        """

        want_results = await page.evaluate(js_want)
        print(f"\n找到 {len(want_results)} 个包含'人想要'的元素:")
        for i, r in enumerate(want_results):
            print(f"  [{i}] top={r['top']}px | text='{r['text']}'")

        # 计算想要数和浏览量的位置关系
        if want_results and view_results:
            want_top = want_results[0]['top']
            print(f"\n主商品想要数位置: {want_top}px")
            print("\n距离想要数最近的浏览量元素:")
            for i, r in enumerate(view_results[:5]):
                distance = abs(r['top'] - want_top)
                print(f"  [{i}] top={r['top']}px | distance={distance}px | text='{r['text']}'")

        # 3. 分析总销量元素
        print("\n" + "="*60)
        print("分析总销量元素 (包含'卖出'和'件')")
        print("="*60)

        js_sales = """
        () => {
            const results = [];
            const allElems = document.querySelectorAll('div, span');

            for (const elem of allElems) {
                const text = elem.textContent || '';
                if (text.includes('卖出') && text.includes('件')) {
                    const rect = elem.getBoundingClientRect();
                    if (rect.top > 0 && rect.top < 1500) {
                        results.push({
                            text: text.trim(),
                            top: rect.top,
                            length: text.length,
                            tagName: elem.tagName,
                            className: elem.className
                        });
                    }
                }
            }

            results.sort((a, b) => a.top - b.top);
            return results.slice(0, 15);
        }
        """

        sales_results = await page.evaluate(js_sales)
        print(f"\n找到 {len(sales_results)} 个包含'卖出'和'件'的元素:")
        for i, r in enumerate(sales_results):
            print(f"  [{i}] top={r['top']}px | len={r['length']} | text='{r['text'][:100]}'")

        # 4. 检查是否有"来闲鱼"
        print("\n" + "="*60)
        print("检查是否有'来闲鱼'文本")
        print("="*60)

        js_laixianyu = """
        () => {
            const results = [];
            const allElems = document.querySelectorAll('*');

            for (const elem of allElems) {
                const text = elem.textContent || '';
                if (text.includes('来闲鱼')) {
                    const rect = elem.getBoundingClientRect();
                    if (rect.top > 0 && rect.top < 1500) {
                        results.push({
                            text: text.trim(),
                            top: rect.top,
                            length: text.length
                        });
                    }
                }
            }

            results.sort((a, b) => a.top - b.top);
            return results.slice(0, 5);
        }
        """

        lai_results = await page.evaluate(js_laixianyu)
        if lai_results:
            print(f"找到 {len(lai_results)} 个包含'来闲鱼'的元素:")
            for i, r in enumerate(lai_results):
                print(f"  [{i}] top={r['top']}px | text='{r['text'][:100]}'")
        else:
            print("未找到包含'来闲鱼'的元素！")

        # 5. 提取实际数据
        print("\n" + "="*60)
        print("尝试提取数据")
        print("="*60)

        # 提取浏览量
        for r in view_results[:5]:
            match = re.search(r'(\d+\.?\d*[万]?)浏览', r['text'])
            if match:
                print(f"✓ 浏览量: {match.group(1)}浏览 (top={r['top']}px)")
                break

        # 提取想要数
        if want_results:
            match = re.search(r'(\d+)人想要', want_results[0]['text'])
            if match:
                print(f"✓ 想要数: {match.group(1)}人想要 (top={want_results[0]['top']}px)")

        # 提取总销量
        for r in sales_results[:5]:
            match = re.search(r'卖出\s*(\d+)\s*件', r['text'])
            if match:
                print(f"✓ 总销量: {match.group(1)}件 (top={r['top']}px)")
                break

        print("\n诊断完成！按回车关闭浏览器...")
        input()

        await browser.close()

if __name__ == "__main__":
    asyncio.run(analyze_page())
