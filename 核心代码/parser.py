import asyncio
import io
import logging
import os
from pathlib import Path
from typing import Any, Dict, Optional, List

from PIL import Image
from bs4 import BeautifulSoup
from playwright.async_api import Page

from .html_parser import (
    parse_all_from_html,
    parse_shop_name_from_html,
    parse_title_from_html,
)

logger = logging.getLogger("xianyu_radar")


async def parse_total_sales(page: Page) -> Dict[str, Optional[Any]]:
    """Parse shop total sales (店铺累计销量) like '卖出993件宝贝'."""
    result: Dict[str, Optional[Any]] = {
        "total_sales": None,
        "raw_text": None,
        "status": "not_found",
    }

    try:
        # 等待销量数据加载（最多3秒）
        try:
            await page.wait_for_selector("xpath=//*[contains(., '卖出') and contains(., '件')]", timeout=3000)
        except Exception:
            logger.debug("[parse_total_sales] 销量元素未在3秒内出现，尝试直接解析")

        # 策略1: 查找最短的"卖出XX件"文本（最精确的匹配）
        try:
            # 使用JavaScript查找所有元素，选择文本最短的匹配
            js_code = """
            () => {
                const allElems = document.querySelectorAll('*');
                let bestMatch = null;
                let bestLength = 999999;

                for (const elem of allElems) {
                    const text = elem.textContent || '';
                    // 查找包含"卖出"和"件"的元素
                    if (text.includes('卖出') && text.includes('件')) {
                        const rect = elem.getBoundingClientRect();
                        // 优先选择页面可见区域
                        if (rect.top > 0 && rect.top < 1500) {
                            // 文本越短越好（避免匹配到包含整个页面的元素）
                            if (text.length < 200) {
                                const match = text.match(/卖出\\s*(\\d+)\\s*件/);
                                if (match) {
                                    // 选择文本最短的匹配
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
            sales_data = await page.evaluate(js_code)
            if sales_data and sales_data.get("sales"):
                sales = int(sales_data["sales"])
                logger.info(f"[parse_total_sales] 从页面(position={sales_data.get('position')}px,len={sales_data.get('length')})获取销量: {sales}")
                return {
                    "total_sales": sales,
                    "raw_text": sales_data.get("text"),
                    "status": "success",
                }
        except Exception as e:
            logger.debug(f"[parse_total_sales] 策略1失败: {e}")

        # 策略2: 使用JavaScript查找页面顶部的店铺销量（备用）- 放宽条件
        try:
            js_code = """
            () => {
                const allDivs = document.querySelectorAll('div, span');
                let bestMatch = null;
                let bestLength = 999999;

                for (const elem of allDivs) {
                    const text = elem.textContent || '';
                    // 查找包含"卖出"和"件"的元素
                    if (text.includes('卖出') && text.includes('件')) {
                        const rect = elem.getBoundingClientRect();
                        // 考虑页面顶部1200px以内的元素
                        if (rect.top > 0 && rect.top < 1200) {
                            // 文本越短越好（优先选择最短的精确匹配）
                            if (text.length < 500) {
                                const match = text.match(/卖出\\s*(\\d+)\\s*件/);
                                if (match) {
                                    // 选择文本最短的匹配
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
            sales_data = await page.evaluate(js_code)
            if sales_data and sales_data.get("sales"):
                sales = int(sales_data["sales"])
                logger.info(f"[parse_total_sales] 从页面顶部(position={sales_data.get('position')}px)获取销量: {sales}")
                return {
                    "total_sales": sales,
                    "raw_text": sales_data.get("text"),
                    "status": "success",
                }
        except Exception as e:
            logger.debug(f"[parse_total_sales] 策略2失败: {e}")

        # 策略3: 使用通用XPath查找（最后备用）
        try:
            await page.wait_for_selector("xpath=//*[contains(., '卖出') and contains(., '件')]", timeout=3000)
        except Exception:
            logger.debug("[parse_total_sales] 销量元素未在3秒内出现，尝试直接解析")

        locator = page.locator("xpath=//*[contains(., '卖出') and contains(., '件')]")
        texts = await locator.all_inner_texts()

        for text in texts:
            normalized = " ".join(text.split())
            if not ("卖出" in normalized and "件" in normalized):
                continue

            # 支持"共卖出 123 件""卖出123件宝贝"等变体
            patterns = [
                r"共\s*卖出\s*([0-9][0-9,]*)\s*件",
                r"卖出\s*([0-9][0-9,]*)\s*件",
            ]
            for pat in patterns:
                match = re.search(pat, normalized)
                if match:
                    sales = int(match.group(1).replace(",", ""))
                    return {
                        "total_sales": sales,
                        "raw_text": normalized,
                        "status": "success",
                    }

            # 记录第一个候选文本，便于调试
            if result["raw_text"] is None:
                result["raw_text"] = normalized

        return result
    except Exception:
        return {
            "total_sales": None,
            "raw_text": None,
            "status": "error",
        }


async def parse_want_count(page: Page) -> Dict[str, Optional[Any]]:
    """Parse want count (想要数) from product page.

    闲鱼页面中想要数通常以以下形式出现：
    - "23人想要"
    - "想要 23"
    - "23想要"
    """
    result: Dict[str, Optional[Any]] = {
        "want_count": None,
        "raw_text": None,
        "status": "not_found",
    }

    try:
        # 等待想要数元素出现（最多2秒）
        try:
            await page.wait_for_selector("xpath=//*[contains(., '人想要')]", timeout=2000)
        except Exception:
            logger.debug("[parse_want_count] 想要数元素未在2秒内出现，尝试直接解析")

        # 策略1: 分别查找想要数和浏览量，然后验证合理性
        try:
            js_code = """
            () => {
                let wantCount = null;
                let viewCount = null;
                let wantPosition = 999999;
                let viewPosition = 999999;

                // 1. 查找想要数（查找页面顶部、文本很短的元素）
                const allElems = document.querySelectorAll('*');
                for (const elem of allElems) {
                    const text = (elem.textContent || '').trim();
                    // 精确匹配"XXXX人想要"格式
                    if (text.match(/^\\d+人想要$/)) {
                        const rect = elem.getBoundingClientRect();
                        if (rect.top < 600 && rect.top > 0) {
                            if (rect.top < wantPosition) {
                                const match = text.match(/(\\d+)人想要/);
                                if (match) {
                                    wantCount = parseInt(match[1]);
                                    wantPosition = rect.top;
                                }
                            }
                        }
                    }
                }

                // 2. 查找浏览量（查找页面顶部、文本很短的元素）
                for (const elem of allElems) {
                    const text = (elem.textContent || '').trim();
                    // 匹配"XXXX浏览"或"X.X万浏览"格式
                    if (text.match(/^(\\d+|\\d+\\.\\d+万)浏览$/)) {
                        const rect = elem.getBoundingClientRect();
                        if (rect.top < 600 && rect.top > 0) {
                            if (rect.top < viewPosition) {
                                let numStr = text.replace('浏览', '');
                                if (numStr.includes('万')) {
                                    viewCount = Math.round(parseFloat(numStr.replace('万', '')) * 10000);
                                } else {
                                    viewCount = parseInt(numStr);
                                }
                                viewPosition = rect.top;
                            }
                        }
                    }
                }

                // 3. 验证数据合理性
                if (wantCount && viewCount) {
                    // 如果想要数 > 浏览量，数据可能不准确，返回null让备用策略处理
                    if (wantCount > viewCount) {
                        return {
                            wantCount: null,
                            viewCount: null,
                            reason: '想要数大于浏览量，数据不合理'
                        };
                    }
                    // 如果两者位置相差太大（超过100px），可能不是同一个商品的数据
                    if (Math.abs(wantPosition - viewPosition) > 100) {
                        return {
                            wantCount: null,
                            viewCount: null,
                            reason: '想要数和浏览量位置相差过大'
                        };
                    }
                    return {
                        wantCount: wantCount,
                        viewCount: viewCount,
                        wantPosition: wantPosition,
                        viewPosition: viewPosition
                    };
                }

                return null;
            }
            """
            data = await page.evaluate(js_code)
            if data and data.get("wantCount") and data.get("viewCount"):
                want = data["wantCount"]
                view = data["viewCount"]
                logger.info(f"[parse_want_count] 验证通过 - 想要数:{want}(pos={data.get('wantPosition')}px), 浏览量:{view}(pos={data.get('viewPosition')}px)")
                return {
                    "want_count": want,
                    "raw_text": f"想要数:{want}, 浏览量:{view}",
                    "status": "success",
                }
            elif data and data.get("reason"):
                logger.debug(f"[parse_want_count] 策略1跳过: {data.get('reason')}")
        except Exception as e:
            logger.debug(f"[parse_want_count] 策略1失败: {e}")

        # 策略2: 查找包含"人想要"的独立元素（备用）
        try:
            js_code = """
            () => {
                const allElements = document.querySelectorAll('*');
                for (const elem of allElements) {
                    const text = (elem.textContent || '').trim();
                    // 精确匹配"XXXX人想要"格式
                    if (text.match(/^\\d+人想要$/)) {
                        return {
                            count: text.match(/(\\d+)人想要/)[1],
                            text: text
                        };
                    }
                }
                return null;
            }
            """
            data = await page.evaluate(js_code)
            if data and data.get("count"):
                count = int(data["count"])
                logger.info(f"[parse_want_count] 从独立元素获取想要数: {count}")
                return {
                    "want_count": count,
                    "raw_text": data.get("text"),
                    "status": "success",
                }
        except Exception as e:
            logger.debug(f"[parse_want_count] 策略2失败: {e}")

        # 策略3: 使用通用XPath（最后备用）
        selectors = [
            "xpath=//*[contains(., '人想要')]",
        ]

        for selector in selectors:
            try:
                locator = page.locator(selector).first
                if await locator.count() > 0:
                    text = await locator.inner_text()
                    normalized = " ".join(text.split())

                    match = re.search(r'(\d+)\s*人想要', normalized)
                    if match:
                        count = int(match.group(1).replace(",", ""))
                        return {
                            "want_count": count,
                            "raw_text": normalized,
                            "status": "success",
                        }
            except Exception:
                continue

        return result
    except Exception:
        return {
            "want_count": None,
            "raw_text": None,
            "status": "error",
        }


async def parse_view_count(page: Page) -> Dict[str, Optional[Any]]:
    """Parse view count (浏览量) from product page.

    闲鱼页面中浏览量通常以以下形式出现：
    - "1.2万浏览"
    - "1200浏览"
    - "浏览 1200"
    - 可能显示为 "1.2万" 需要转换
    """
    result: Dict[str, Optional[Any]] = {
        "view_count": None,
        "raw_text": None,
        "status": "not_found",
    }

    def parse_number(num_str: str) -> Optional[int]:
        """处理带"万"的数字，如 "1.2万" -> 12000"""
        num_str = num_str.strip().replace(",", "")
        if "万" in num_str:
            try:
                return int(float(num_str.replace("万", "")) * 10000)
            except ValueError:
                return None
        try:
            return int(num_str)
        except ValueError:
            return None

    try:
        # 策略1: 查找独立的浏览量元素（必须与想要数位置接近）- 放宽位置限制
        try:
            js_code = """
            () => {
                // 1. 先找想要数的位置
                let wantPosition = null;
                const allElems = document.querySelectorAll('*');
                for (const elem of allElems) {
                    const text = (elem.textContent || '').trim();
                    if (text.match(/^\\d+人想要$/)) {
                        const rect = elem.getBoundingClientRect();
                        if (rect.top < 600 && rect.top > 0) {
                            if (!wantPosition || rect.top < wantPosition) {
                                wantPosition = rect.top;
                            }
                        }
                    }
                }

                // 2. 查找浏览量（如果找到想要数，必须在附近；否则找页面最上面的）
                let bestMatch = null;
                let bestPosition = 999999;

                for (const elem of allElems) {
                    const text = (elem.textContent || '').trim();
                    if (text.match(/^(\\d+|\\d+\\.\\d+万)\\s*浏览$/)) {
                        const rect = elem.getBoundingClientRect();
                        if (rect.top < 600 && rect.top > 0) {
                            // 如果找到想要数，位置必须接近（放宽到150px）
                            if (wantPosition !== null) {
                                if (Math.abs(rect.top - wantPosition) <= 150) {
                                    if (rect.top < bestPosition) {
                                        let numStr = text.replace(/\\s*浏览/, '');
                                        let count;
                                        if (numStr.includes('万')) {
                                            count = Math.round(parseFloat(numStr.replace('万', '')) * 10000);
                                        } else {
                                            count = parseInt(numStr);
                                        }
                                        bestMatch = {
                                            countStr: numStr,
                                            count: count,
                                            text: text,
                                            position: rect.top,
                                            wantPosition: wantPosition
                                        };
                                        bestPosition = rect.top;
                                    }
                                }
                            } else {
                                // 没找到想要数，找页面最上面的浏览量
                                if (rect.top < bestPosition) {
                                    let numStr = text.replace(/\\s*浏览/, '');
                                    let count;
                                    if (numStr.includes('万')) {
                                        count = Math.round(parseFloat(numStr.replace('万', '')) * 10000);
                                    } else {
                                        count = parseInt(numStr);
                                    }
                                    bestMatch = {
                                        countStr: numStr,
                                        count: count,
                                        text: text,
                                        position: rect.top,
                                        wantPosition: null
                                    };
                                    bestPosition = rect.top;
                                }
                            }
                        }
                    }
                }

                return bestMatch;
            }
            """
            data = await page.evaluate(js_code)
            if data and data.get("count"):
                count = data["count"]
                logger.info(f"[parse_view_count] 获取浏览量:{count}(pos={data.get('position')}px, 想要数pos={data.get('wantPosition')}px)")
                return {
                    "view_count": count,
                    "raw_text": data.get("text"),
                    "status": "success",
                }
        except Exception as e:
            logger.debug(f"[parse_view_count] 策略1失败: {e}")

        # 策略2: 查找页面顶部包含"浏览"的短文本元素（更宽松的匹配）
        try:
            js_code = """
            () => {
                const allElems = document.querySelectorAll('*');
                let bestMatch = null;
                let bestPosition = 999999;

                for (const elem of allElems) {
                    const text = (elem.textContent || '').trim();
                    // 查找包含"浏览"的短文本
                    if (text.includes('浏览') && text.length < 100) {
                        // 匹配数字+浏览的格式
                        const match = text.match(/(\\d+\\.?\\d*万?)\\s*浏览/);
                        if (match) {
                            const rect = elem.getBoundingClientRect();
                            // 优先选择页面顶部的元素
                            if (rect.top > 0 && rect.top < 800) {
                                if (!bestMatch || rect.top < bestPosition) {
                                    bestMatch = {
                                        countStr: match[1],
                                        text: text,
                                        position: rect.top
                                    };
                                    bestPosition = rect.top;
                                }
                            }
                        }
                    }
                }
                return bestMatch;
            }
            """
            data = await page.evaluate(js_code)
            if data and data.get("countStr"):
                count = parse_number(data["countStr"])
                if count is not None:
                    logger.info(f"[parse_view_count] 从页面顶部(position={data.get('position')}px)获取浏览量: {count}")
                    return {
                        "view_count": count,
                        "raw_text": data.get("text"),
                        "status": "success",
                    }
        except Exception as e:
            logger.debug(f"[parse_view_count] 策略2失败: {e}")

        # 策略3: 使用通用XPath（最后备用）
        try:
            locator = page.locator("xpath=//*[contains(., '浏览')]").first
            if await locator.count() > 0:
                text = await locator.inner_text()
                normalized = " ".join(text.split())

                match = re.search(r'(\d+[万]?|\d+\.\d+万)\s*浏览', normalized)
                if match:
                    count = parse_number(match.group(1))
                    if count is not None:
                        return {
                            "view_count": count,
                            "raw_text": normalized,
                            "status": "success",
                        }
        except Exception as e:
            logger.debug(f"[parse_view_count] 策略3失败: {e}")

        return result
    except Exception:
        return {
            "view_count": None,
            "raw_text": None,
            "status": "error",
        }


async def parse_price(page: Page) -> Dict[str, Optional[Any]]:
    """Parse product price (价格) from product page.

    闲鱼商品详情页的正确价格获取策略：
    1. 优先使用特定的价格 class 选择器
    2. 从页面内容区提取价格
    3. 注意：避免匹配推荐商品、运费等非主价格

    价格合理范围：0.01元（1分） - 5000元（限制上限避免匹配推荐商品价格）
    """
    result: Dict[str, Optional[Any]] = {
        "price": None,
        "raw_text": None,
        "status": "not_found",
    }

    def parse_price_number(price_str: str) -> Optional[int]:
        """解析价格字符串为整数（分）"""
        # 移除所有空格和逗号
        price_str = price_str.strip().replace(",", "").replace(" ", "")
        # 提取数字部分
        # 匹配 ¥123, ￥123, 123元, 123 等
        match = re.search(r'[\¥￥]?\s*(\d+(?:\.\d+)?)', price_str)
        if match:
            try:
                # 转换为整数（单位：分）
                price_float = float(match.group(1))
                return int(price_float * 100)
            except ValueError:
                return None
        return None

    try:
        # ===== 策略0: 使用JavaScript精确查找包含价格+想要数+浏览量的元素 =====
        try:
            js_code = """
            () => {
                const allDivs = document.querySelectorAll('div[class], span[class]');
                for (const elem of allDivs) {
                    const text = elem.textContent || '';
                    // 查找同时包含"¥"、"人想要"和"浏览"的元素（主要数据区域特征）
                    if (text.includes('¥') && text.includes('人想要') && text.includes('浏览')) {
                        // 匹配价格，避免匹配到 "¥4.9032" (4.90 + 32人想要)
                        // 使用正则查找独立的¥价格
                        const match = text.match(/¥\\s*(\\d+(?:\\.\\d+)?)/);
                        if (match) {
                            const price = parseFloat(match[1]);
                            // 价格合理性检查：0.01-5000元
                            if (price >= 0.01 && price <= 5000) {
                                return {
                                    price: price,
                                    text: text.trim()
                                };
                            }
                        }
                    }
                }
                return null;
            }
            """
            data = await page.evaluate(js_code)
            if data and data.get("price"):
                price_value = data["price"]
                price_cents = int(price_value * 100)
                logger.info(f"[parse_price] 从主数据区获取价格: {price_value}元")
                return {
                    "price": price_cents,
                    "raw_text": data.get("text"),
                    "status": "success",
                }
        except Exception as e:
            logger.debug(f"[parse_price] 策略0失败: {e}")

        # ===== 策略1: 使用精确的价格 class 选择器 =====
        # 这些是闲鱼常用的价格 class 名称
        precise_selectors = [
            ".price-content",           # 价格内容区
            ".item-price",              # 商品价格
            "[class*='price-container']",  # 价格容器
            "[class*='price-wrap']",     # 价格包裹层
            "[class*='price-main']",     # 主价格区域
            ".main-price",              # 主价格
        ]

        for selector in precise_selectors:
            try:
                locator = page.locator(selector).first
                if await locator.count() > 0:
                    text = await locator.inner_text()
                    normalized = " ".join(text.split())

                    price = parse_price_number(normalized)
                    # 闲鱼商品合理价格范围：0.01元（1分） - 5000元
                    # 限制上限避免匹配推荐商品的虚高价格
                    if price is not None and 1 <= price <= 500000:
                        logger.info(f"[parse_price] 从选择器 {selector} 获取价格: {price / 100:.2f}元")
                        return {
                            "price": price,
                            "raw_text": normalized,
                            "status": "success",
                        }
            except Exception:
                continue

        # ===== 策略2: 从 meta 标签获取 =====
        try:
            meta_price = await page.locator("meta[property='og:price:amount']").first.get_attribute("content")
            if meta_price:
                price = parse_price_number(meta_price)
                if price is not None and 1 <= price <= 500000:
                    logger.info(f"[parse_price] 从 og:price:amount 获取价格: {price / 100:.2f}元")
                    return {
                        "price": price,
                        "raw_text": meta_price,
                        "status": "success",
                    }
        except Exception:
            pass

        # ===== 策略3: 从页面主要价格区域获取 =====
        # 使用更精确的选择器，避免匹配推荐商品
        try:
            # 只在商品详情区域查找价格
            price_locators = [
                # 商品信息区域的 class 选择器
                ".desc-info-container .price",  # 商品描述区的价格
                ".item-info .price",  # 商品信息区的价格
                # 主商品价格区域
                ".main-item-price",
            ]

            for selector in price_locators:
                try:
                    locator = page.locator(selector).first
                    if await locator.count() > 0:
                        text = await locator.inner_text()
                        if text:
                            normalized = " ".join(str(text).split())
                            price = parse_price_number(normalized)
                            if price is not None and 1 <= price <= 500000:
                                logger.info(f"[parse_price] 从选择器 {selector} 获取价格: {price / 100:.2f}元")
                                return {
                                    "price": price,
                                    "raw_text": normalized,
                                    "status": "success",
                                }
                except Exception:
                    continue
        except Exception:
            pass

        # ===== 策略4: HTML 解析后备方案 =====
        try:
            html = await page.content()
            # 搜索价格模式，但更严格的匹配
            price_patterns = [
                r'¥\s*(\d{1,5}(?:,\d{3})*(?:\.\d{1,2})?)\s*(?=\s*元|$|<|\s)',  # ¥123 后面跟元或结束符
                r'￥\s*(\d{1,5}(?:,\d{3})*(?:\.\d{1,2})?)\s*(?=\s*元|$|<)',
            ]
            for pattern in price_patterns:
                matches = re.finditer(pattern, html)
                for match in matches:
                    price_str = match.group(1)
                    price = parse_price_number(f"¥{price_str}")
                    if price is not None and 1 <= price <= 500000:
                        logger.info(f"[parse_price] 从HTML获取价格: {price / 100:.2f}元")
                        return {
                            "price": price,
                            "raw_text": price_str,
                            "status": "success",
                        }
        except Exception:
            pass

        logger.warning("[parse_price] 未能解析到商品价格")
        return result
    except Exception as e:
        logger.error(f"[parse_price] 解析出错: {e}")
        return {
            "price": None,
            "raw_text": None,
            "status": "error",
        }


async def parse_product_title(page: Page) -> Dict[str, Optional[Any]]:
    """Parse product title (商品标题) from product page.

    闲鱼商品详情页的正确标题获取策略：
    1. 优先使用页面 <title> 标签（最可靠，包含实际商品标题）
    2. 后备使用 og:title meta 标签
    注意：不要使用页面中的 [class*='title'] 选择器，因为会匹配到推荐列表中其他商品的标题
    """
    result: Dict[str, Optional[Any]] = {
        "title": None,
        "raw_text": None,
        "status": "not_found",
    }

    try:
        # ===== 策略1: 从页面 <title> 标签获取（最可靠） =====
        try:
            page_title = await page.title()
            if page_title:
                # 移除闲鱼后缀，保留实际商品标题
                title = page_title
                suffixes = [" - 闲鱼", " - 逛鱼", "_闲鱼", "_逛鱼", "｜闲鱼", "｜逛鱼",
                            "_闲鱼", "_淘宝", " - 淘宝", "｜淘宝"]
                for suffix in suffixes:
                    if suffix in title:
                        title = title.replace(suffix, "")
                        break
                title = title.strip()
                if title and 5 <= len(title) <= 200:
                    logger.info(f"[parse_product_title] 从页面 <title> 获取: {title[:50]}...")
                    return {
                        "title": title,
                        "raw_text": title,
                        "status": "success",
                    }
        except Exception as e:
            logger.debug(f"[parse_product_title] 页面 <title> 获取失败: {e}")

        # ===== 策略2: 从 og:title meta 标签获取 =====
        try:
            meta_title = await page.locator("meta[property='og:title']").first.get_attribute("content")
            if meta_title and meta_title.strip():
                logger.info(f"[parse_product_title] 从 og:title meta 获取: {meta_title[:50]}...")
                return {
                    "title": meta_title.strip(),
                    "raw_text": meta_title,
                    "status": "success",
                }
        except Exception as e:
            logger.debug(f"[parse_product_title] og:title 获取失败: {e}")

        # ===== 策略3: HTML 后备解析 =====
        try:
            html = await page.content()
            html_result = parse_title_from_html(html)
            if html_result.get("title"):
                logger.info(f"[parse_product_title] HTML 后备解析成功: {html_result['title'][:50]}...")
                return html_result
        except Exception as e:
            logger.debug(f"[parse_product_title] HTML 后备解析失败: {e}")

        logger.warning("[parse_product_title] 未能解析到商品标题")
        return result
    except Exception as e:
        logger.error(f"[parse_product_title] 解析出错: {e}")
        return {
            "title": None,
            "raw_text": None,
            "status": "error",
        }


async def parse_shop_name(page: Page) -> Dict[str, Optional[Any]]:
    """Parse shop name (店铺名/卖家名) from product page.

    闲鱼商品详情页的正确店铺名获取策略：
    1. 优先使用 item-user-info-nick 选择器（当前商品的实际卖家）
    2. 后备使用 userId 链接文本
    3. 最后使用 HTML 解析
    注意：不要使用 seller-text 等选择器，因为会匹配到推荐列表中其他商品的店铺名
    """
    result: Dict[str, Optional[Any]] = {
        "shop_name": None,
        "raw_text": None,
        "status": "not_found",
    }

    try:
        # ===== 策略1: 使用 item-user-info-nick 选择器（当前商品的实际卖家） =====
        try:
            # item-user-info-nick 是商品详情页卖家信息的正确选择器
            locator = page.locator("[class*='item-user-info-nick' i]")
            count = await locator.count()
            if count > 0:
                text = await locator.first.inner_text()
                text = text.strip()
                if text and 1 <= len(text) <= 30:
                    # 验证这是用户名而不是其他文本
                    if any(c.isalpha() or '\u4e00' <= c <= '\u9fff' for c in text):
                        logger.info(f"[parse_shop_name] 从 item-user-info-nick 获取: {text}")
                        return {
                            "shop_name": text,
                            "raw_text": text,
                            "status": "success",
                        }
        except Exception as e:
            logger.debug(f"[parse_shop_name] item-user-info-nick 查找失败: {e}")

        # ===== 策略2: 从 item-user-info-container 区域获取 =====
        try:
            # 查找商品用户信息容器内的昵称
            container = page.locator("[class*='item-user-info' i], [class*='itemUser' i]")
            count = await container.count()
            if count > 0:
                # 在容器内查找包含 nick 或 name 的元素
                for i in range(min(count, 3)):
                    try:
                        name_locator = container.nth(i).locator("[class*='nick' i], [class*='name' i]")
                        name_count = await name_locator.count()
                        if name_count > 0:
                            text = await name_locator.first.inner_text()
                            text = text.strip()
                            if text and 1 <= len(text) <= 30:
                                exclude_words = ["关注", "粉丝", "宝贝", "信用", "芝麻", "登录", "注册", "首页"]
                                if not any(word in text for word in exclude_words):
                                    if any(c.isalpha() or '\u4e00' <= c <= '\u9fff' for c in text):
                                        logger.info(f"[parse_shop_name] 从 item-user-info 区域获取: {text}")
                                        return {
                                            "shop_name": text,
                                            "raw_text": text,
                                            "status": "success",
                                        }
                    except Exception:
                        continue
        except Exception as e:
            logger.debug(f"[parse_shop_name] item-user-info 区域查找失败: {e}")

        # ===== 策略3: 从 userId 链接获取（商品详情页的用户链接） =====
        try:
            url = page.url
            if "goofish.com" in url or "2.taobao.com" in url:
                # 查找商品用户信息区域的 userId 链接
                user_links = await page.locator("a[href*='userId']").all()
                for link in user_links[:5]:  # 只检查前5个
                    try:
                        text = await link.inner_text()
                        text = text.strip()
                        if text and 2 <= len(text) <= 20:
                            # 排除功能文字
                            if not any(word in text for word in ["进入", "店铺", "主页", "的全部", "关注"]):
                                logger.info(f"[parse_shop_name] 从 userId 链接获取: {text}")
                                return {
                                    "shop_name": text,
                                    "raw_text": text,
                                    "status": "success",
                                }
                    except Exception:
                        continue
        except Exception as e:
            logger.debug(f"[parse_shop_name] userId 链接查找失败: {e}")

        # ===== 策略4: HTML 后备解析 =====
        try:
            html = await page.content()
            html_result = parse_shop_name_from_html(html)
            if html_result.get("shop_name"):
                logger.info(f"[parse_shop_name] HTML 后备解析成功: {html_result['shop_name']}")
                return html_result
        except Exception as e:
            logger.debug(f"[parse_shop_name] HTML 后备解析失败: {e}")

        logger.warning("[parse_shop_name] 未能解析到店铺名")
        return result
    except Exception as e:
        logger.error(f"[parse_shop_name] 解析出错: {e}")
        return {
            "shop_name": None,
            "raw_text": None,
            "status": "error",
        }


async def parse_product_info(page: Page) -> Dict[str, Optional[Any]]:
    """Parse all product info: title, shop_name, total_sales, want_count, view_count, price, shop_url, images, description.

    Returns a combined dict with all parsed information.
    """
    # 并发解析所有信息
    sales_result = await parse_total_sales(page)
    want_result = await parse_want_count(page)
    view_result = await parse_view_count(page)
    title_result = await parse_product_title(page)
    shop_result = await parse_shop_name(page)
    price_result = await parse_price(page)
    shop_url_result = await parse_shop_url(page)
    images_result = await parse_product_images(page)
    description_result = await parse_product_description(page)

    # 确定整体状态
    statuses = [
        sales_result.get("status"),
        want_result.get("status"),
        view_result.get("status"),
        title_result.get("status"),
        shop_result.get("status"),
        price_result.get("status"),
    ]

    # 如果全部成功则 success，全部失败则 error，否则 partial
    if all(s == "success" for s in statuses):
        overall_status = "success"
    elif all(s == "not_found" for s in statuses):
        overall_status = "not_found"
    elif all(s == "error" for s in statuses):
        overall_status = "error"
    else:
        overall_status = "partial"

    return {
        "title": title_result.get("title"),
        "shop_name": shop_result.get("shop_name"),
        "total_sales": sales_result.get("total_sales"),
        "want_count": want_result.get("want_count"),
        "view_count": view_result.get("view_count"),
        "price": price_result.get("price"),
        "shop_url": shop_url_result.get("shop_url"),
        "main_image": images_result.get("main_image"),
        "images": images_result.get("images"),
        "description": description_result.get("description"),
        "status": overall_status,
        "title_raw": title_result.get("raw_text"),
        "shop_raw": shop_result.get("raw_text"),
        "sales_raw": sales_result.get("raw_text"),
        "want_raw": want_result.get("raw_text"),
        "view_raw": view_result.get("raw_text"),
        "price_raw": price_result.get("raw_text"),
        "shop_url_raw": shop_url_result.get("raw_text"),
        "images_raw": images_result.get("raw_text"),
        "description_raw": description_result.get("raw_text"),
    }


# 向后兼容：保留旧函数名
parse_total_sales_v2 = parse_product_info


async def parse_shop_homepage(page: Page) -> Dict[str, Optional[Any]]:
    """Parse shop homepage (店铺主页) information.

    闲鱼店铺主页通常包含：
    - 店铺名称
    - 店铺总销量（在店铺首页显示）
    - 店铺简介等

    Returns:
        Dict with shop_name, total_sales, and other available info
    """
    result: Dict[str, Optional[Any]] = {
        "shop_name": None,
        "total_sales": None,
        "raw_text": None,
        "status": "not_found",
    }

    try:
        # 等待页面加载
        await page.wait_for_load_state("domcontentloaded", timeout=5000)

        # ===== 解析店铺名称 =====
        try:
            # 店铺名称通常在特定的元素中
            shop_name_selectors = [
                "[class*='shop-name']",
                "[class*='shopName']",
                ".shop-title",
                "[class*='user-nick']",
                "[class*='nickName']",
            ]

            for selector in shop_name_selectors:
                try:
                    locator = page.locator(selector).first
                    if await locator.count() > 0:
                        text = await locator.inner_text()
                        if text and text.strip():
                            result["shop_name"] = text.strip()
                            logger.info(f"[parse_shop_homepage] 店铺名称: {result['shop_name']}")
                            break
                except Exception:
                    continue
        except Exception as e:
            logger.debug(f"[parse_shop_homepage] 解析店铺名称失败: {e}")

        # ===== 解析店铺总销量 =====
        try:
            # 店铺首页的销量文本可能是 "在售宝贝 xxx 件" 或 "已售 xxx 件"
            # 尝试多种模式
            sales_selectors = [
                "xpath=//*[contains(text(), '在售') and contains(text(), '件')]",
                "xpath=//*[contains(text(), '已售') and contains(text(), '件')]",
                "xpath=//*[contains(text(), '宝贝') and contains(text(), '件')]",
                "[class*='sales-count']",
                "[class*='sold-count']",
            ]

            for selector in sales_selectors:
                try:
                    locator = page.locator(selector).first
                    if await locator.count() > 0:
                        text = await locator.inner_text()
                        if text:
                            normalized = " ".join(text.split())
                            # 提取数字
                            match = re.search(r'(\d+(?:,\d{3})*)', normalized)
                            if match:
                                sales = int(match.group(1).replace(",", ""))
                                result["total_sales"] = sales
                                logger.info(f"[parse_shop_homepage] 店铺销量: {sales}")
                                break
                except Exception:
                    continue
        except Exception as e:
            logger.debug(f"[parse_shop_homepage] 解析销量失败: {e}")

        # ===== 设置状态 =====
        if result["shop_name"] or result["total_sales"]:
            result["status"] = "success"
        else:
            result["status"] = "partial"

        return result

    except Exception as e:
        logger.error(f"[parse_shop_homepage] 解析出错: {e}")
        return {
            "shop_name": None,
            "total_sales": None,
            "raw_text": None,
            "status": "error",
        }


async def parse_user_id(page: Page) -> Dict[str, Optional[Any]]:
    """Parse real user ID (userId) from product page.

    闲鱼商品页面中真实的 userId 在页面内的链接中，
    如 <a href="...?userId=2206656329811">。

    Returns:
        Dict with user_id and status
    """
    result: Dict[str, Optional[Any]] = {
        "user_id": None,
        "raw_text": None,
        "status": "not_found",
    }

    try:
        await page.wait_for_load_state("domcontentloaded", timeout=5000)

        # 使用 JavaScript 查找页面中的 userId
        js_code = """
        () => {
            // 查找所有链接中的 userId 参数
            const links = document.querySelectorAll('a[href*="userId"]');
            for (const link of links) {
                const href = link.href;
                // 匹配 userId= 或 userId= （大小写不敏感）
                const match = href.match(/[?&]userId[=]([^&]+)/i);
                if (match) {
                    return match[1];
                }
            }
            return null;
        }
        """

        user_id = await page.evaluate(js_code)
        if user_id:
            result["user_id"] = user_id
            result["status"] = "success"
            logger.info(f"[parse_user_id] 找到 userId: {user_id}")
            return result

        # 备用方法：从 URL 参数提取
        try:
            from urllib.parse import parse_qs, urlparse
            current_url = page.url
            qs = parse_qs(urlparse(current_url).query)
            if "userId" in qs:
                result["user_id"] = qs["userId"][0]
                result["status"] = "success"
                logger.info(f"[parse_user_id] 从URL提取 userId: {qs['userId'][0]}")
                return result
        except:
            pass

        logger.warning("[parse_user_id] 未找到 userId")
        return result

    except Exception as e:
        logger.error(f"[parse_user_id] 解析出错: {e}")
        return {
            "user_id": None,
            "raw_text": None,
            "status": "error",
        }


async def parse_product_id(page: Page) -> Dict[str, Optional[Any]]:
    """Parse product ID (商品ID) from product page.

    闲鱼商品ID通常在 URL 的 id 参数中，如:
    https://www.goofish.com/item?id=974995900978

    Returns:
        Dict with product_id and status
    """
    result: Dict[str, Optional[Any]] = {
        "product_id": None,
        "raw_text": None,
        "status": "not_found",
    }

    try:
        # 从 URL 参数中提取商品ID
        from urllib.parse import parse_qs, urlparse
        current_url = page.url
        qs = parse_qs(urlparse(current_url).query)

        # 闲鱼商品ID通常在 'id' 参数中
        if "id" in qs:
            product_id = qs["id"][0]
            result["product_id"] = product_id
            result["status"] = "success"
            logger.info(f"[parse_product_id] 从URL提取商品ID: {product_id}")
            return result

        logger.warning("[parse_product_id] 未找到商品ID")
        return result

    except Exception as e:
        logger.error(f"[parse_product_id] 解析出错: {e}")
        return {
            "product_id": None,
            "raw_text": None,
            "status": "error",
        }


async def parse_shop_url(page: Page) -> Dict[str, Optional[Any]]:
    """Parse shop URL (店铺链接) from product page.

    闲鱼商品详情页通常有店铺链接，指向卖家店铺主页。

    Returns:
        Dict with shop_url and status
    """
    result: Dict[str, Optional[Any]] = {
        "shop_url": None,
        "raw_text": None,
        "status": "not_found",
    }

    try:
        # 等待页面加载
        await page.wait_for_load_state("domcontentloaded", timeout=5000)

        # 方法1: 查找包含 userId 或 shop 的链接
        try:
            # 查找所有链接元素
            links = await page.locator("a[href]").all()

            for link in links:
                href = await link.get_attribute("href")
                if href:
                    # 检查是否是店铺链接
                    # 店铺链接通常包含 userId= 或 /shop/
                    if "userid=" in href.lower() or "/shop/" in href.lower():
                        # 构建完整URL
                        if href.startswith("//"):
                            shop_url = "https:" + href
                        elif href.startswith("/"):
                            shop_url = "https://goofish.com" + href
                        else:
                            shop_url = href

                        result["shop_url"] = shop_url
                        result["status"] = "success"
                        logger.info(f"[parse_shop_url] 找到店铺链接: {shop_url}")
                        return result
        except Exception as e:
            logger.debug(f"[parse_shop_url] 方法1查找失败: {e}")

        # 方法2: 从页面URL提取店铺链接（如果当前URL包含userId）
        try:
            current_url = page.url
            if "userid=" in current_url.lower() or "userid=" in current_url.lower():
                # 提取userId参数
                import urllib.parse
                parsed = urllib.parse.urlparse(current_url)
                params = urllib.parse.parse_qs(parsed.query)
                userid = params.get("userid") or params.get("userId") or params.get("userId")
                if userid:
                    # 构建店铺链接
                    shop_url = f"https://goofish.com/shop?userid={userid[0]}"
                    result["shop_url"] = shop_url
                    result["status"] = "success"
                    logger.info(f"[parse_shop_url] 从URL提取店铺链接: {shop_url}")
                    return result
        except Exception as e:
            logger.debug(f"[parse_shop_url] 方法2查找失败: {e}")

        # 方法3: 查找店铺名称/卖家名称区域，点击或获取其链接
        try:
            # 店铺名称/卖家名称通常有链接
            shop_link_selectors = [
                ".shop-name a",
                ".seller-name a",
                "[class*='shop'] a[href]",
                "[class*='seller'] a[href]",
                "xpath=//*[contains(@class, 'user') or contains(@class, 'shop')]//a[@href]",
            ]

            for selector in shop_link_selectors:
                locator = page.locator(selector).first
                if await locator.count() > 0:
                    href = await locator.get_attribute("href")
                    if href:
                        if href.startswith("//"):
                            shop_url = "https:" + href
                        elif href.startswith("/"):
                            shop_url = "https://goofish.com" + href
                        else:
                            shop_url = href

                        result["shop_url"] = shop_url
                        result["status"] = "success"
                        logger.info(f"[parse_shop_url] 从店铺名称链接找到: {shop_url}")
                        return result
        except Exception as e:
            logger.debug(f"[parse_shop_url] 方法3查找失败: {e}")

        return result

    except Exception as e:
        logger.error(f"[parse_shop_url] 解析出错: {e}")
        return {
            "shop_url": None,
            "raw_text": None,
            "status": "error",
        }


async def parse_product_images(page: Page) -> Dict[str, Optional[Any]]:
    """Parse product images (商品图片) from product page.

    闲鱼商品详情页通常有商品图片，包括主图和详情图。

    Returns:
        Dict with images (list of URLs) and status
    """
    result: Dict[str, Optional[Any]] = {
        "images": [],
        "main_image": None,
        "raw_text": None,
        "status": "not_found",
    }

    try:
        # 等待页面加载
        await page.wait_for_load_state("domcontentloaded", timeout=5000)

        images = []

        # 方法1: 查找商品主图（通常在轮播图中）
        try:
            # 图片通常在以下位置
            image_selectors = [
                ".swiper-slide img",
                ".gallery img",
                ".product-images img",
                "[class*='image'] img[src]",
                "[class*='gallery'] img[src]",
                "xpath=//img[contains(@src, 'pic1') or contains(@src, 'pic')]",
            ]

            for selector in image_selectors:
                try:
                    locator = page.locator(selector)
                    count = await locator.count()
                    if count > 0:
                        for i in range(min(count, 10)):  # 最多获取10张图片
                            img = locator.nth(i)
                            src = await img.get_attribute("src")
                            if src:
                                # 过滤掉小图标和无用图片
                                if any(x in src.lower() for x in ["icon", "logo", "avatar", "avatar_"]):
                                    continue

                                # 构建完整URL
                                if src.startswith("//"):
                                    src = "https:" + src
                                elif src.startswith("/"):
                                    src = "https://goofish.com" + src

                                # 去重
                                if src not in images:
                                    images.append(src)

                                if len(images) >= 10:  # 限制最多10张
                                    break

                        if images:
                            logger.info(f"[parse_product_images] 找到 {len(images)} 张图片")
                            break
                except Exception:
                    continue
        except Exception as e:
            logger.debug(f"[parse_product_images] 方法1查找失败: {e}")

        # 方法2: 从页面 HTML 解析
        if not images:
            try:
                html = await page.content()
                soup = BeautifulSoup(html, "html.parser")

                # 查找所有图片标签
                for img in soup.find_all("img", src=True):
                    src = img["src"]

                    # 过滤条件
                    if any(x in src.lower() for x in ["icon", "logo", "avatar", "button", "arrow"]):
                        continue

                    # 优先选择大图
                    if any(x in src for x in ["pic1", "pic2", "pic3", "large", "original"]):
                        if src.startswith("//"):
                            src = "https:" + src
                        elif src.startswith("/"):
                            src = "https://goofish.com" + src

                        if src not in images:
                            images.append(src)

                            if len(images) >= 10:
                                break

                if images:
                    logger.info(f"[parse_product_images] 从HTML找到 {len(images)} 张图片")
            except Exception as e:
                logger.debug(f"[parse_product_images] 方法2查找失败: {e}")

        # 设置结果
        if images:
            result["images"] = images
            result["main_image"] = images[0]
            result["status"] = "success"
        else:
            result["status"] = "not_found"

        return result

    except Exception as e:
        logger.error(f"[parse_product_images] 解析出错: {e}")
        return {
            "images": [],
            "main_image": None,
            "raw_text": None,
            "status": "error",
        }


async def parse_product_description(page: Page) -> Dict[str, Optional[Any]]:
    """Parse product description (商品描述) from product page.

    闲鱼商品描述采集策略（基于实际页面分析）：
    1. span[class^='desc--'] - 真实商品描述位置（CSS Modules）
    2. 页面标题（备用方案，通常包含完整商品描述）
    3. og:description meta 标签
    4. 普通 description meta 标签
    5. 页面内容扫描

    Returns:
        Dict with description text and status
    """
    result: Dict[str, Optional[Any]] = {
        "description": None,
        "raw_text": None,
        "source": None,
        "status": "not_found",
    }

    try:
        # 等待页面加载
        await page.wait_for_load_state("domcontentloaded", timeout=5000)
        import asyncio
        await asyncio.sleep(0.5)  # 等待动态内容加载

        # ===== 方法1: 从 span[class^='desc--'] 获取（真实描述位置）=====
        try:
            # 使用属性选择器匹配以 'desc--' 开头的 class
            desc_elem = page.locator("span[class^='desc--']").first
            if await desc_elem.count() > 0:
                text = await desc_elem.inner_text()
                if text and len(text.strip()) > 5:
                    desc = text.strip()[:2000]  # 商品描述可能较长
                    result["description"] = desc
                    result["raw_text"] = text
                    result["source"] = "span.desc--"
                    result["status"] = "success"
                    logger.info(f"[parse_product_description] 从span.desc--获取: {desc[:80]}...")
                    return result
        except Exception as e:
            logger.debug(f"[parse_product_description] 方法1(span.desc--)失败: {e}")

        # ===== 方法2: 从页面标题获取（备用方案）=====
        try:
            title = await page.title()
            if title:
                # 移除闲鱼后缀，保留实际商品描述
                suffixes = [
                    " - 闲鱼", " - 逛鱼", "_闲鱼", "_逛鱼",
                    "｜闲鱼", "｜逛鱼", "｜淘宝",
                    " - 淘宝", "_淘宝", " - 淘宝网"
                ]
                for suffix in suffixes:
                    if suffix in title:
                        title = title.replace(suffix, "")
                        break

                title = title.strip()
                if title and len(title) > 5:
                    result["description"] = title[:500]
                    result["raw_text"] = title
                    result["source"] = "title"
                    result["status"] = "success"
                    logger.info(f"[parse_product_description] 从标题获取: {title[:50]}...")
                    return result
        except Exception as e:
            logger.debug(f"[parse_product_description] 方法2(标题)失败: {e}")

        # ===== 方法3: 从 og:description meta 标签获取 =====
        try:
            og_desc = await page.locator("meta[property='og:description']").first.get_attribute("content")
            if og_desc and og_desc.strip() and len(og_desc.strip()) > 5:
                desc = og_desc.strip()[:500]
                result["description"] = desc
                result["raw_text"] = og_desc
                result["source"] = "og:description"
                result["status"] = "success"
                logger.info(f"[parse_product_description] 从og:description获取: {desc[:50]}...")
                return result
        except Exception as e:
            logger.debug(f"[parse_product_description] 方法3失败: {e}")

        # ===== 方法4: 从普通 description meta 标签获取 =====
        try:
            meta_desc = await page.locator("meta[name='description']").first.get_attribute("content")
            # 检查是否是平台通用描述，如果是则跳过
            if meta_desc and "闲鱼，中国领先的" not in meta_desc:
                meta_desc = meta_desc.strip()
                if len(meta_desc) > 5 and len(meta_desc) < 200:
                    desc = meta_desc[:500]
                    result["description"] = desc
                    result["raw_text"] = meta_desc
                    result["source"] = "meta:description"
                    result["status"] = "success"
                    logger.info(f"[parse_product_description] 从meta:description获取: {desc[:50]}...")
                    return result
        except Exception as e:
            logger.debug(f"[parse_product_description] 方法4失败: {e}")

        # ===== 方法5: 尝试其他选择器 =====
        try:
            # 尝试其他可能的描述选择器
            fallback_selectors = [
                "div[class*='desc']",
                "[class*='description']",
                ".item-description",
                "#description"
            ]

            for selector in fallback_selectors:
                try:
                    elements = await page.locator(selector).all()
                    for elem in elements[:3]:
                        text = await elem.inner_text()
                        if text and 15 < len(text.strip()) < 2000:
                            # 过滤导航和按钮
                            nav_words = ["首页", "返回", "收藏", "举报", "客服", "立即购买", "加入购物车", "更多", "展开"]
                            if not any(nav in text for nav in nav_words):
                                result["description"] = text.strip()[:2000]
                                result["raw_text"] = text
                                result["source"] = f"fallback:{selector}"
                                result["status"] = "success"
                                logger.info(f"[parse_product_description] 从{selector}获取: {text.strip()[:80]}...")
                                return result
                except:
                    continue
        except Exception as e:
            logger.debug(f"[parse_product_description] 方法5失败: {e}")

        logger.warning("[parse_product_description] 所有方法均未获取到商品描述")
        return result

    except Exception as e:
        logger.error(f"[parse_product_description] 解析出错: {e}")
        return {
            "description": None,
            "raw_text": None,
            "source": None,
            "status": "error",
        }


async def download_image_with_playwright(
    page: Page,
    url: str,
    save_path: str,
    timeout: int = 15000
) -> str:
    """Download single image using Playwright (preserves cookies/auth).

    使用 Playwright 的 API 下载图片，保留浏览器上下文和 cookies，
    这样可以绕过防盗链保护。

    Args:
        page: Playwright page object (for context)
        url: Image URL
        save_path: Local file path to save
        timeout: Request timeout in milliseconds

    Returns:
        Actual saved file path, or empty string if failed
    """
    try:
        # Ensure parent directory exists
        Path(save_path).parent.mkdir(parents=True, exist_ok=True)

        # 使用 Playwright 的 context 下载
        # 获取页面所在的 context
        context = page.context

        # 创建新的 page 来下载图片，避免影响主页面
        download_page = await context.new_page()

        try:
            # 导航到图片 URL
            response = await download_page.goto(url, wait_until="domcontentloaded", timeout=timeout)

            if response and response.ok:
                # 获取响应内容
                buffer = await response.body()

                # 检查是否是有效的图片（至少 1KB）
                if len(buffer) < 1024:
                    logger.debug(f"[download_image] Image too small: {len(buffer)} bytes - {url}")
                    return ""

                # 检查是否是图片
                content_type = response.headers.get('content-type', '')

                # 如果返回的是 GIF 且非常小，可能是 404 占位图
                if 'gif' in content_type and len(buffer) < 5000:
                    logger.debug(f"[download_image] Got small GIF (likely 404 placeholder): {url}")
                    return ""

                # 确定文件扩展名
                is_webp = 'webp' in content_type
                if 'png' in content_type:
                    ext = '.png'
                elif is_webp:
                    ext = '.jpg'  # webp 转换为 jpg
                elif 'jpeg' in content_type or 'jpg' in content_type:
                    ext = '.jpg'
                elif 'gif' in content_type:
                    ext = '.gif'
                else:
                    ext = '.jpg'  # 默认

                # 更新保存路径的扩展名
                if not save_path.endswith(ext):
                    save_path = str(Path(save_path).with_suffix(ext))

                # 如果是 webp，转换为 jpg
                if is_webp:
                    try:
                        img = Image.open(io.BytesIO(buffer))
                        # 转换为 RGB（处理 RGBA 模式）
                        if img.mode in ('RGBA', 'LA', 'P'):
                            # 创建白色背景
                            background = Image.new('RGB', img.size, (255, 255, 255))
                            if img.mode == 'P':
                                img = img.convert('RGBA')
                            if img.mode in ('RGBA', 'LA'):
                                background.paste(img, mask=img.split()[-1])
                            else:
                                background.paste(img)
                            img = background
                        elif img.mode != 'RGB':
                            img = img.convert('RGB')

                        # 保存为 JPG
                        img.save(save_path, 'JPEG', quality=95)
                        logger.debug(f"[download_image] Converted WebP to JPG: {save_path}")
                    except Exception as e:
                        logger.warning(f"[download_image] Failed to convert WebP, saving as .webp: {e}")
                        save_path = str(Path(save_path).with_suffix('.webp'))
                        with open(save_path, 'wb') as f:
                            f.write(buffer)
                else:
                    # 直接保存原始文件
                    with open(save_path, 'wb') as f:
                        f.write(buffer)

                logger.debug(f"[download_image] Downloaded: {len(buffer)} bytes - {url[:60]}...")
                return save_path
            else:
                status = response.status if response else "No response"
                logger.debug(f"[download_image] Failed: {status} - {url}")
                return ""

        finally:
            await download_page.close()

    except Exception as e:
        logger.debug(f"[download_image] Failed: {url} - {e}")
        return ""


async def download_product_images(
    product_id: str,
    images: List[str],
    page: Page,
    base_dir: str = "data/images",
    max_count: int = 10
) -> Dict[str, Any]:
    """Download all product images for a shop using Playwright.

    Args:
        product_id: Product ID (used as folder name)
        images: List of image URLs
        page: Playwright page object (for context/cookies)
        base_dir: Base directory for images
        max_count: Max number of images to download

    Returns:
        Dict with download results
    """
    result = {
        "success": [],
        "failed": [],
        "local_paths": [],
        "status": "success" if images else "no_images"
    }

    if not images:
        return result

    # Create product directory (using product_id as folder name)
    product_dir = Path(base_dir) / product_id
    product_dir.mkdir(parents=True, exist_ok=True)

    # Limit number of images
    images_to_download = images[:max_count]

    for idx, img_url in enumerate(images_to_download):
        # 临时文件名，扩展名会在下载时根据 Content-Type 调整
        filename = f"image_{idx + 1}.jpg"
        save_path = str(product_dir / filename)

        # 下载图片（使用 Playwright，保留上下文）
        saved_path = await download_image_with_playwright(page, img_url, save_path)

        if saved_path:
            result["success"].append({"url": img_url, "path": saved_path})
            result["local_paths"].append(saved_path)
        else:
            result["failed"].append({"url": img_url, "error": "Download failed"})

        # 短暂延迟避免过快
        await asyncio.sleep(0.2)

    logger.info(f"[download_product_images] Product {product_id}: {len(result['success'])} succeeded, {len(result['failed'])} failed")

    return result
