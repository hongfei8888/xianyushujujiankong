"""
飞书多维表格数据写入模块

功能：
1. 将采集的闲鱼数据自动写入飞书多维表格
2. 支持增量更新
3. 自动计算爆品评分
4. 支持数据可视化配置

准备工作：
1. 创建飞书应用，获取 app_id 和 app_secret
2. 开启多维表格权限
3. 创建多维表格并获取 bitable_id
4. 创建数据表并获取 table_id

文档：https://open.feishu.cn/document/server-docs/docs/bitable-v1/app-table
"""

import requests
import json
import logging
from typing import Dict, List, Optional, Any
from datetime import date, datetime
from pathlib import Path

logger = logging.getLogger(__name__)


class FeishuBitableClient:
    """飞书多维表格客户端"""

    def __init__(self, app_id: str, app_secret: str, bitable_id: str, table_id: str):
        """
        初始化客户端

        Args:
            app_id: 飞书应用的 App ID
            app_secret: 飞书应用的 App Secret
            bitable_id: 多维表格 ID (URL 中的 /base/xxxxx 部分)
            table_id: 数据表 ID (URL 中的 /tbl/xxxxx 部分)
        """
        self.app_id = app_id
        self.app_secret = app_secret
        self.bitable_id = bitable_id
        self.table_id = table_id
        self.tenant_access_token = None
        self.base_url = "https://open.feishu.cn/open-apis"

    def get_tenant_access_token(self) -> str:
        """获取 tenant_access_token"""
        url = f"{self.base_url}/auth/v3/tenant_access_token/internal"
        payload = {
            "app_id": self.app_id,
            "app_secret": self.app_secret
        }
        response = requests.post(url, json=payload)
        data = response.json()

        if data.get("code") != 0:
            raise Exception(f"获取 token 失败: {data}")

        self.tenant_access_token = data["tenant_access_token"]
        return self.tenant_access_token

    def _ensure_token(self):
        """确保 token 有效"""
        if not self.tenant_access_token:
            self.get_tenant_access_token()

    def _get_headers(self) -> Dict[str, str]:
        """获取请求头"""
        self._ensure_token()
        return {
            "Authorization": f"Bearer {self.tenant_access_token}",
            "Content-Type": "application/json"
        }

    def add_record(self, fields: Dict[str, Any]) -> Dict[str, Any]:
        """
        添加一条记录到多维表格

        Args:
            fields: 字段数据，格式为 {"字段名": 值, ...}

        Returns:
            API 响应结果
        """
        url = f"{self.base_url}/bitable/v1/apps/{self.bitable_id}/tables/{self.table_id}/records"
        response = requests.post(url, headers=self._get_headers(), json={"fields": fields})
        return response.json()

    def batch_add_records(self, records: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        批量添加记录（最多500条）

        Args:
            records: 记录列表，每条记录格式为 {"fields": {"字段名": 值, ...}}

        Returns:
            API 响应结果
        """
        url = f"{self.base_url}/bitable/v1/apps/{self.bitable_id}/tables/{self.table_id}/records/batch_create"
        response = requests.post(url, headers=self._get_headers(), json={"records": records})
        return response.json()

    def update_record(self, record_id: str, fields: Dict[str, Any]) -> Dict[str, Any]:
        """
        更新一条记录

        Args:
            record_id: 记录 ID
            fields: 要更新的字段数据

        Returns:
            API 响应结果
        """
        url = f"{self.base_url}/bitable/v1/apps/{self.bitable_id}/tables/{self.table_id}/records/{record_id}"
        response = requests.put(url, headers=self._get_headers(), json={"fields": fields})
        return response.json()

    def query_records(
        self,
        filter_conditions: Optional[Dict] = None,
        sort: Optional[List[Dict]] = None,
        page_size: int = 100
    ) -> List[Dict[str, Any]]:
        """
        查询记录

        Args:
            filter_conditions: 筛选条件，格式为 {"conjunction": "and", "conditions": [...]}
            sort: 排序条件，格式为 [{"field_name": "字段名", "desc": true}]
            page_size: 每页数量

        Returns:
            记录列表
        """
        url = f"{self.base_url}/bitable/v1/apps/{self.bitable_id}/tables/{self.table_id}/records"
        params = {"page_size": page_size}

        if filter_conditions:
            params["filter"] = json.dumps(filter_conditions)
        if sort:
            params["sort"] = json.dumps(sort)

        response = requests.get(url, headers=self._get_headers(), params=params)
        data = response.json()

        if data.get("code") != 0:
            logger.error(f"查询记录失败: {data}")
            return []

        return data.get("data", {}).get("items", [])

    def get_record_by_product_url(self, product_url: str) -> Optional[Dict[str, Any]]:
        """根据商品链接查询记录"""
        records = self.query_records(
            filter_conditions={
                "conjunction": "and",
                "conditions": [
                    {
                        "field_name": "商品链接",
                        "operator": "is",
                        "value": [product_url]
                    }
                ]
            }
        )
        return records[0] if records else None


class FeishuDataWriter:
    """飞书数据写入器 - 闲鱼爆品雷达专用"""

    # 爆品评分权重
    WEIGHTS = {
        "sales_growth": 0.3,      # 销量增长率
        "conversion_rate": 0.2,   # 转化率
        "growth_streak": 0.2,     # 连续增长天数
        "want_growth": 0.3        # 想要数增长率
    }

    def __init__(self, client: FeishuBitableClient):
        self.client = client

    def calculate_hot_score(
        self,
        sales_growth: Optional[float] = None,
        conversion_rate: Optional[float] = None,
        growth_streak: int = 0,
        want_growth: Optional[float] = None
    ) -> float:
        """
        计算爆品评分 (0-100)

        评分公式：
        销量增长率 × 0.3 + 转化率 × 0.2 + 连续增长天数 × 2 × 0.2 + 想要数增长率 × 0.3
        """
        score = 0.0

        # 销量增长率贡献 (0-30分)
        if sales_growth is not None:
            score += min(abs(sales_growth) / 100 * 30, 30)

        # 转化率贡献 (0-20分)
        if conversion_rate is not None:
            score += min(conversion_rate / 10 * 20, 20)

        # 连续增长天数贡献 (0-20分)
        score += min(growth_streak * 2, 20)

        # 想要数增长率贡献 (0-30分)
        if want_growth is not None:
            score += min(abs(want_growth) / 100 * 30, 30)

        return round(score, 1)

    def append_daily_log(
        self,
        date_str: str,
        shop_id: str,
        shop_name: str,
        title: str,
        product_url: str,
        total_sales: Optional[int] = None,
        delta: Optional[int] = None,
        want_count: Optional[int] = None,
        delta_want: Optional[int] = None,
        view_count: Optional[int] = None,
        delta_view: Optional[int] = None,
        price: Optional[int] = None,
        conversion_rate: Optional[float] = None,
        growth_streak: int = 0,
    ) -> Dict[str, Any]:
        """
        写入每日采集数据到飞书多维表格

        字段映射：
        - 日期: date 类型
        - 店铺ID: text 类型
        - 店铺名: text 类型
        - 商品标题: text 类型
        - 商品链接: url 类型
        - 总销量: number 类型
        - 销量日增: number 类型
        - 想要数: number 类型
        - 想要日增: number 类型
        - 浏览量: number 类型
        - 浏览日增: number 类型
        - 价格(元): number 类型
        - 转化率(%): number 类型
        - 连续增长天数: number 类型
        - 爆品评分: number 类型
        - 标签: text 类型 (多选)
        """
        # 计算爆品评分
        hot_score = self.calculate_hot_score(
            sales_growth=delta,
            conversion_rate=conversion_rate,
            growth_streak=growth_streak,
            want_growth=delta_want
        )

        # 生成标签
        labels = self._generate_labels(delta, conversion_rate, growth_streak, hot_score)

        # 价格转换（分 -> 元）
        price_yuan = None
        if price is not None:
            price_yuan = round(price / 100, 2)

        # 构建字段数据
        fields = {
            "日期": date_str,  # ISO 8601 格式: "2025-01-01"
            "店铺ID": shop_id,
            "店铺名": shop_name,
            "商品标题": title,
            "商品链接": product_url,
            "总销量": total_sales,
            "销量日增": delta,
            "想要数": want_count,
            "想要日增": delta_want,
            "浏览量": view_count,
            "浏览日增": delta_view,
            "价格(元)": price_yuan,
            "转化率(%)": conversion_rate,
            "连续增长天数": growth_streak,
            "爆品评分": hot_score,
            "标签": labels
        }

        # 移除 None 值
        fields = {k: v for k, v in fields.items() if v is not None}

        # 查找是否已存在该商品的数据
        existing_record = self.client.get_record_by_product_url(product_url)

        if existing_record:
            # 更新现有记录
            record_id = existing_record["record_id"]
            result = self.client.update_record(record_id, fields)
            logger.info(f"[飞书] 更新记录: {title}, 爆品评分: {hot_score}")
        else:
            # 创建新记录
            result = self.client.add_record(fields)
            logger.info(f"[飞书] 新增记录: {title}, 爆品评分: {hot_score}")

        return result

    def _generate_labels(
        self,
        delta: Optional[int],
        conversion_rate: Optional[float],
        growth_streak: int,
        hot_score: float
    ) -> List[str]:
        """生成标签"""
        labels = []

        if hot_score >= 80:
            labels.append("🔥超爆款")
        elif hot_score >= 60:
            labels.append("爆款")
        elif hot_score >= 40:
            labels.append("潜力款")

        if delta and delta >= 50:
            labels.append("📈销量激增")

        if conversion_rate and conversion_rate >= 10:
            labels.append("高转化")

        if growth_streak >= 7:
            labels.append("🚀持续增长")

        if delta and delta < -20:
            labels.append("⚠️销量下滑")

        return labels if labels else ["普通"]


# 使用示例
if __name__ == "__main__":
    """
    配置示例：

    1. 创建飞书应用：https://open.feishu.cn/app
    2. 权限配置：开启 "bitable:app" 权限
    3. 创建多维表格，字段配置：
       - 日期 (Date)
       - 店铺ID (Text)
       - 店铺名 (Text)
       - 商品标题 (Text)
       - 商品链接 (URL)
       - 总销量 (Number)
       - 销量日增 (Number)
       - 想要数 (Number)
       - 想要日增 (Number)
       - 浏览量 (Number)
       - 浏览日增 (Number)
       - 价格(元) (Number)
       - 转化率(%) (Number)
       - 连续增长天数 (Number)
       - 爆品评分 (Number)
       - 标签 (Multi-select)
    """

    # 配置信息（请替换为实际值）
    APP_ID = "cli_xxxxxxxxxxxxx"
    APP_SECRET = "xxxxxxxxxxxxxxxxxxxx"
    BITABLE_ID = "basexxxxxxxxxxxx"  # 从 URL 中获取
    TABLE_ID = "tblxxxxxxxxxxxx"     # 从 URL 中获取

    # 创建客户端
    client = FeishuBitableClient(APP_ID, APP_SECRET, BITABLE_ID, TABLE_ID)
    writer = FeishuDataWriter(client)

    # 写入数据示例
    result = writer.append_daily_log(
        date_str="2025-01-01",
        shop_id="123456",
        shop_name="测试店铺",
        title="测试商品",
        product_url="https://www.example.com/product/123",
        total_sales=1000,
        delta=50,
        want_count=100,
        delta_want=10,
        view_count=2000,
        delta_view=200,
        price=9900,  # 分
        conversion_rate=5.0,
        growth_streak=3
    )

    print(json.dumps(result, ensure_ascii=False, indent=2))
