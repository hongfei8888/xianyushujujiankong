"""
HTML-based parser for 闲鱼 product information.

This module provides fallback parsing using BeautifulSoup when Playwright selectors fail.
It can parse from saved HTML snapshots or directly from page HTML content.
"""

import logging
import re
from typing import Any, Dict, Optional

from bs4 import BeautifulSoup, Tag

logger = logging.getLogger("xianyu_radar")


def parse_title_from_html(html: str) -> Dict[str, Optional[Any]]:
    """Parse product title from HTML content using BeautifulSoup.

    闲鱼商品详情页的正确标题获取策略：
    1. 优先使用页面 <title> 标签（最可靠）
    2. 后备使用 og:title meta 标签
    注意：不要使用页面中的 [class*='title'] 选择器，因为会匹配到推荐列表中其他商品的标题
    """
    result = {
        "title": None,
        "raw_text": None,
        "status": "not_found",
    }

    try:
        soup = BeautifulSoup(html, "lxml")

        # ===== 策略1: 从页面 <title> 标签获取（最可靠） =====
        title_tag = soup.find("title")
        if title_tag:
            title_text = title_tag.get_text(strip=True)
            # 移除闲鱼后缀，保留实际商品标题
            suffixes = [" - 闲鱼", " - 逛鱼", "_闲鱼", "_逛鱼", "｜闲鱼", "｜逛鱼",
                        "_闲鱼", "_淘宝", " - 淘宝", "｜淘宝"]
            for suffix in suffixes:
                if suffix in title_text:
                    title_text = title_text.replace(suffix, "")
                    break
            title_text = title_text.strip()
            if title_text and len(title_text) >= 5:
                logger.info(f"[html_parser] 从页面 <title> 获取标题: {title_text[:50]}...")
                return {
                    "title": title_text,
                    "raw_text": title_text,
                    "status": "success",
                }

        # ===== 策略2: 从 og:title meta 标签获取 =====
        og_title = soup.find("meta", property="og:title")
        if og_title and og_title.get("content"):
            title = og_title["content"].strip()
            if title and len(title) >= 5:
                logger.info(f"[html_parser] 从 og:title 获取标题: {title[:50]}...")
                return {
                    "title": title,
                    "raw_text": title,
                    "status": "success",
                }

        logger.warning("[html_parser] 未能从 HTML 解析到商品标题")
        return result

    except Exception as e:
        logger.error(f"[html_parser] 解析标题出错: {e}")
        return {
            "title": None,
            "raw_text": None,
            "status": "error",
        }


def parse_shop_name_from_html(html: str) -> Dict[str, Optional[Any]]:
    """Parse shop name from HTML content using BeautifulSoup.

    闲鱼商品详情页的正确店铺名获取策略：
    1. 优先使用 item-user-info-nick 类（当前商品的实际卖家）
    2. 后备使用 userId 链接文本
    注意：不要使用 seller-text 等类，因为会匹配到推荐列表中其他商品的店铺名
    """
    result = {
        "shop_name": None,
        "raw_text": None,
        "status": "not_found",
    }

    try:
        soup = BeautifulSoup(html, "lxml")

        # ===== 策略1: 查找 item-user-info-nick 类（当前商品的实际卖家） =====
        nick_elements = soup.find_all(class_=re.compile(r"item-user-info-nick", re.I))
        for elem in nick_elements[:3]:  # 最多检查前3个
            text = elem.get_text(strip=True)
            if text and 1 <= len(text) <= 30:
                # 验证这是用户名而不是其他文本
                if any(c.isalpha() or '\u4e00' <= c <= '\u9fff' for c in text):
                    logger.info(f"[html_parser] 从 item-user-info-nick 获取店铺名: {text}")
                    return {
                        "shop_name": text,
                        "raw_text": text,
                        "status": "success",
                    }

        # ===== 策略2: 从 item-user-info-container 区域获取 =====
        container = soup.find(class_=re.compile(r"item-user-info", re.I))
        if container:
            # 在容器内查找包含 nick 的类
            nick_elem = container.find(class_=re.compile(r"nick", re.I))
            if nick_elem:
                text = nick_elem.get_text(strip=True)
                if text and 1 <= len(text) <= 30:
                    exclude_words = ["关注", "粉丝", "宝贝", "信用", "芝麻", "登录", "注册", "首页"]
                    if not any(word in text for word in exclude_words):
                        if any(c.isalpha() or '\u4e00' <= c <= '\u9fff' for c in text):
                            logger.info(f"[html_parser] 从 item-user-info 区域获取店铺名: {text}")
                            return {
                                "shop_name": text,
                                "raw_text": text,
                                "status": "success",
                            }

        # ===== 策略3: 从 userId 链接获取用户名 =====
        user_links = soup.find_all("a", href=re.compile(r"userId", re.I))
        for link in user_links[:10]:
            text = link.get_text(strip=True)
            if text and 2 <= len(text) <= 20:
                # 排除功能文字
                if not any(word in text for word in ["进入", "店铺", "主页", "的全部", "关注"]):
                    logger.info(f"[html_parser] 从 userId 链接获取店铺名: {text}")
                    return {
                        "shop_name": text,
                        "raw_text": text,
                        "status": "success",
                    }

        logger.warning("[html_parser] 未能从 HTML 解析到店铺名")
        return result

    except Exception as e:
        logger.error(f"[html_parser] 解析店铺名出错: {e}")
        return {
            "shop_name": None,
            "raw_text": None,
            "status": "error",
        }


def parse_total_sales_from_html(html: str) -> Dict[str, Optional[Any]]:
    """Parse total sales from HTML content using BeautifulSoup."""
    result = {
        "total_sales": None,
        "raw_text": None,
        "status": "not_found",
    }

    try:
        soup = BeautifulSoup(html, "lxml")

        # 查找包含"卖出"和"件"的文本
        all_text = soup.get_text(separator=" ", strip=True)
        # 使用正则表达式匹配
        patterns = [
            r"共\s*卖出\s*([0-9][0-9,]*)\s*件",
            r"卖出\s*([0-9][0-9,]*)\s*件",
        ]

        for pattern in patterns:
            match = re.search(pattern, all_text)
            if match:
                sales = int(match.group(1).replace(",", ""))
                logger.debug(f"[html_parser] 解析到总销量: {sales}")
                return {
                    "total_sales": sales,
                    "raw_text": match.group(0),
                    "status": "success",
                }

        return result

    except Exception as e:
        logger.error(f"[html_parser] 解析总销量出错: {e}")
        return {
            "total_sales": None,
            "raw_text": None,
            "status": "error",
        }


def parse_want_count_from_html(html: str) -> Dict[str, Optional[Any]]:
    """Parse want count from HTML content using BeautifulSoup."""
    result = {
        "want_count": None,
        "raw_text": None,
        "status": "not_found",
    }

    try:
        soup = BeautifulSoup(html, "lxml")
        all_text = soup.get_text(separator=" ", strip=True)

        patterns = [
            r"(\d+)\s*人想要",
            r"(\d+)\s*想要",
            r"想要\s*(\d+)",
            r"(\d+)想要",
        ]

        for pattern in patterns:
            match = re.search(pattern, all_text)
            if match:
                count = int(match.group(1).replace(",", ""))
                logger.debug(f"[html_parser] 解析到想要数: {count}")
                return {
                    "want_count": count,
                    "raw_text": match.group(0),
                    "status": "success",
                }

        return result

    except Exception as e:
        logger.error(f"[html_parser] 解析想要数出错: {e}")
        return {
            "want_count": None,
            "raw_text": None,
            "status": "error",
        }


def parse_view_count_from_html(html: str) -> Dict[str, Optional[Any]]:
    """Parse view count from HTML content using BeautifulSoup."""
    result = {
        "view_count": None,
        "raw_text": None,
        "status": "not_found",
    }

    try:
        soup = BeautifulSoup(html, "lxml")
        all_text = soup.get_text(separator=" ", strip=True)

        def parse_number(num_str: str) -> Optional[int]:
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

        patterns = [
            r"([\d.]+万?)\s*浏览",
            r"浏览\s*([\d.]+万?)",
            r"(\d+)\s*浏览",
            r"浏览\s*(\d+)",
        ]

        for pattern in patterns:
            match = re.search(pattern, all_text)
            if match:
                count = parse_number(match.group(1))
                if count is not None:
                    logger.debug(f"[html_parser] 解析到浏览量: {count}")
                    return {
                        "view_count": count,
                        "raw_text": match.group(0),
                        "status": "success",
                    }

        return result

    except Exception as e:
        logger.error(f"[html_parser] 解析浏览量出错: {e}")
        return {
            "view_count": None,
            "raw_text": None,
            "status": "error",
        }


def parse_all_from_html(html: str) -> Dict[str, Optional[Any]]:
    """Parse all product info from HTML content."""
    title_result = parse_title_from_html(html)
    shop_result = parse_shop_name_from_html(html)
    sales_result = parse_total_sales_from_html(html)
    want_result = parse_want_count_from_html(html)
    view_result = parse_view_count_from_html(html)

    return {
        "title": title_result.get("title"),
        "shop_name": shop_result.get("shop_name"),
        "total_sales": sales_result.get("total_sales"),
        "want_count": want_result.get("want_count"),
        "view_count": view_result.get("view_count"),
        "title_raw": title_result.get("raw_text"),
        "shop_raw": shop_result.get("raw_text"),
        "sales_raw": sales_result.get("raw_text"),
        "want_raw": want_result.get("raw_text"),
        "view_raw": view_result.get("raw_text"),
    }
