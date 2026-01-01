"""
增强的数据分析模块

功能：
1. 爆品智能识别
2. 销量预测（简单线性回归）
3. 异常预警
4. 价格竞争力分析
5. 最佳上架时间推荐
"""

import logging
from typing import Dict, List, Optional, Tuple
from datetime import date, timedelta
from collections import defaultdict
import statistics

logger = logging.getLogger(__name__)


class ProductAnalyzer:
    """商品数据分析器"""

    def __init__(self, logs: Dict[str, List[Dict]]):
        """
        初始化分析器

        Args:
            logs: 商品日志数据，格式为 {shop_id: [{date, total, delta, want, view, ...}, ...}]
        """
        self.logs = logs

    def identify_hot_products(
        self,
        top_n: int = 20,
        min_sales: int = 100,
        min_days: int = 3
    ) -> List[Dict]:
        """
        识别爆品

        评分标准：
        - 销量增长率 (30%)
        - 转化率 (20%)
        - 连续增长天数 (20%)
        - 想要数增长率 (30%)

        Args:
            top_n: 返回前 N 个爆品
            min_sales: 最低销量要求
            min_days: 最少采集天数

        Returns:
            爆品列表，按评分降序排列
        """
        hot_products = []

        for shop_id, entries in self.logs.items():
            if len(entries) < min_days:
                continue

            # 获取最新数据
            latest = entries[0]  # 已按日期降序排序
            total_sales = latest.get("total")
            if not total_sales or total_sales < min_sales:
                continue

            # 计算各项指标
            sales_growth = self._calculate_growth_rate(entries, "total")
            want_growth = self._calculate_growth_rate(entries, "want")
            conversion_rate = self._calculate_avg_conversion_rate(entries)
            growth_streak = self._calculate_growth_streak(entries)

            # 计算爆品评分
            hot_score = (
                min(abs(sales_growth or 0) / 100 * 30, 30) +
                min((conversion_rate or 0) / 10 * 20, 20) +
                min(growth_streak * 2, 20) +
                min(abs(want_growth or 0) / 100 * 30, 30)
            )

            hot_products.append({
                "shop_id": shop_id,
                "title": latest.get("title"),
                "url": latest.get("url"),
                "shop_name": latest.get("name"),
                "total_sales": total_sales,
                "sales_growth": sales_growth,
                "conversion_rate": conversion_rate,
                "growth_streak": growth_streak,
                "want_growth": want_growth,
                "hot_score": round(hot_score, 1),
                "latest_date": latest.get("date")
            })

        # 按评分降序排序
        hot_products.sort(key=lambda x: x["hot_score"], reverse=True)
        return hot_products[:top_n]

    def predict_sales(
        self,
        shop_id: str,
        days_ahead: int = 7
    ) -> Optional[Dict[str, any]]:
        """
        预测未来销量（简单线性回归）

        Args:
            shop_id: 商品 ID
            days_ahead: 预测未来几天

        Returns:
            预测结果，包含预测值和置信度
        """
        if shop_id not in self.logs:
            return None

        entries = self.logs[shop_id]
        if len(entries) < 3:
            return None

        # 提取日期和销量
        data = []
        base_date = entries[0]["date"]

        for e in entries:
            days_from_base = (base_date - e["date"]).days
            total = e.get("total")
            if total is not None:
                data.append((days_from_base, total))

        if len(data) < 3:
            return None

        # 简单线性回归
        x = [d[0] for d in data]
        y = [d[1] for d in data]

        n = len(x)
        sum_x = sum(x)
        sum_y = sum(y)
        sum_xy = sum(x[i] * y[i] for i in range(n))
        sum_x2 = sum(xi ** 2 for xi in x)

        # 计算斜率和截距
        denominator = n * sum_x2 - sum_x ** 2
        if denominator == 0:
            return None

        slope = (n * sum_xy - sum_x * sum_y) / denominator
        intercept = (sum_y - slope * sum_x) / n

        # 预测未来值
        predictions = []
        for i in range(1, days_ahead + 1):
            future_days = -i  # 未来几天
            pred_sales = round(slope * future_days + intercept)
            predictions.append({
                "date": base_date + timedelta(days=i),
                "predicted_sales": max(0, pred_sales)
            })

        # 计算拟合度 (R²)
        y_mean = statistics.mean(y)
        ss_tot = sum((yi - y_mean) ** 2 for yi in y)
        ss_res = sum((y[i] - (slope * x[i] + intercept)) ** 2 for i in range(n))
        r_squared = 1 - (ss_res / ss_tot) if ss_tot > 0 else 0

        return {
            "shop_id": shop_id,
            "predictions": predictions,
            "r_squared": round(r_squared, 3),
            "confidence": "高" if r_squared > 0.8 else "中" if r_squared > 0.5 else "低"
        }

    def detect_anomalies(
        self,
        threshold_drop: float = 0.3,
        threshold_surge: float = 0.5
    ) -> List[Dict]:
        """
        检测异常情况

        - 销量突然下降 > threshold_drop
        - 销量突然激增 > threshold_surge
        - 转化率异常低

        Args:
            threshold_drop: 下降阈值（如 0.3 = 30%）
            threshold_surge: 激增阈值（如 0.5 = 50%）

        Returns:
            异常列表
        """
        anomalies = []

        for shop_id, entries in self.logs.items():
            if len(entries) < 2:
                continue

            latest = entries[0]
            previous = entries[1]

            total_latest = latest.get("total") or 0
            total_previous = previous.get("total") or 0

            if total_previous > 0:
                change_rate = (total_latest - total_previous) / total_previous

                # 检测销量下降
                if change_rate < -threshold_drop:
                    anomalies.append({
                        "type": "销量下降",
                        "shop_id": shop_id,
                        "title": latest.get("title"),
                        "shop_name": latest.get("name"),
                        "previous_sales": total_previous,
                        "latest_sales": total_latest,
                        "change_rate": round(change_rate * 100, 1),
                        "severity": "高" if change_rate < -threshold_drop * 2 else "中"
                    })

                # 检测销量激增
                elif change_rate > threshold_surge:
                    anomalies.append({
                        "type": "销量激增",
                        "shop_id": shop_id,
                        "title": latest.get("title"),
                        "shop_name": latest.get("name"),
                        "previous_sales": total_previous,
                        "latest_sales": total_latest,
                        "change_rate": round(change_rate * 100, 1),
                        "severity": "关注"
                    })

            # 检测转化率异常
            conversion_latest = self._calculate_conversion_rate(latest)
            if conversion_latest is not None and conversion_latest < 1:
                anomalies.append({
                    "type": "低转化率",
                    "shop_id": shop_id,
                    "title": latest.get("title"),
                    "shop_name": latest.get("name"),
                    "conversion_rate": conversion_latest,
                    "severity": "中"
                })

        return anomalies

    def analyze_price_competitiveness(
        self,
        shop_id: str,
        all_logs: Optional[Dict] = None
    ) -> Optional[Dict]:
        """
        分析价格竞争力

        对比同类商品价格，给出定价建议

        Args:
            shop_id: 商品 ID
            all_logs: 所有商品数据（用于对比）

        Returns:
            价格分析结果
        """
        if shop_id not in self.logs:
            return None

        entries = self.logs[shop_id]
        latest = entries[0]
        price_yuan = latest.get("price")

        if price_yuan is None:
            return None

        price = price_yuan / 100  # 转换为元

        # 获取同类商品价格对比（如果提供了 all_logs）
        competitors = []
        if all_logs:
            for sid, ents in all_logs.items():
                if sid == shop_id:
                    continue
                comp_latest = ents[0] if ents else None
                if comp_latest:
                    comp_price = comp_latest.get("price")
                    if comp_price:
                        competitors.append(comp_price / 100)

        result = {
            "shop_id": shop_id,
            "title": latest.get("title"),
            "price": round(price, 2),
            "total_sales": latest.get("total"),
        }

        if competitors:
            avg_price = statistics.mean(competitors)
            median_price = statistics.median(competitors)
            min_price = min(competitors)
            max_price = max(competitors)

            result.update({
                "market_avg": round(avg_price, 2),
                "market_median": round(median_price, 2),
                "market_min": round(min_price, 2),
                "market_max": round(max_price, 2),
                "price_position": "低于均价" if price < avg_price else "高于均价",
                "price_diff_percent": round((price - avg_price) / avg_price * 100, 1)
            })

        return result

    def recommend_upload_time(self, shop_id: str) -> Optional[Dict]:
        """
        推荐最佳上架/更新时间

        基于历史数据分析销量增长的时间规律

        Args:
            shop_id: 商品 ID

        Returns:
            时间推荐结果
        """
        if shop_id not in self.logs:
            return None

        entries = self.logs[shop_id]
        if len(entries) < 3:
            return None

        # 分析每天的日增量
        daily_deltas = []
        for e in entries:
            delta = e.get("delta")
            date_obj = e.get("date")
            if delta is not None and date_obj:
                daily_deltas.append({
                    "date": date_obj,
                    "delta": delta,
                    "weekday": date_obj.weekday()  # 0=周一, 6=周日
                })

        if not daily_deltas:
            return None

        # 计算平均日增量（按星期几）
        weekday_avg = defaultdict(list)
        for d in daily_deltas:
            weekday_avg[d["weekday"]].append(d["delta"])

        weekday_performance = {}
        for wd, deltas in weekday_avg.items():
            weekday_performance[wd] = statistics.mean(deltas)

        # 找出最佳星期
        best_weekday = max(weekday_performance.items(), key=lambda x: x[1])

        weekday_names = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]

        return {
            "shop_id": shop_id,
            "title": self.logs[shop_id][0].get("title"),
            "best_weekday": weekday_names[best_weekday[0]],
            "best_weekday_avg_delta": round(best_weekday[1], 1),
            "weekday_performance": {
                weekday_names[wd]: round(avg, 1)
                for wd, avg in sorted(weekday_performance.items(), key=lambda x: x[1], reverse=True)
            }
        }

    def _calculate_growth_rate(self, entries: List[Dict], field: str) -> Optional[float]:
        """计算增长率"""
        if len(entries) < 2:
            return None

        latest_val = entries[0].get(field)
        earliest_val = entries[-1].get(field)

        if latest_val is None or earliest_val is None or earliest_val == 0:
            return None

        return round((latest_val - earliest_val) / earliest_val * 100, 1)

    def _calculate_avg_conversion_rate(self, entries: List[Dict]) -> Optional[float]:
        """计算平均转化率"""
        rates = []
        for e in entries:
            want = e.get("want")
            view = e.get("view")
            if view and view > 0 and want is not None:
                rates.append(want / view * 100)

        return round(statistics.mean(rates), 2) if rates else None

    def _calculate_growth_streak(self, entries: List[Dict]) -> int:
        """计算连续增长天数"""
        streak = 0
        for i, e in enumerate(entries):
            delta = e.get("delta")
            if delta is not None and delta > 0:
                streak += 1
            else:
                break
        return streak

    def _calculate_conversion_rate(self, entry: Dict) -> Optional[float]:
        """计算单条记录的转化率"""
        want = entry.get("want")
        view = entry.get("view")
        if view and view > 0 and want is not None:
            return round(want / view * 100, 2)
        return None


class MarketInsightGenerator:
    """市场洞察生成器"""

    def __init__(self, analyzer: ProductAnalyzer):
        self.analyzer = analyzer

    def generate_daily_report(self) -> Dict[str, any]:
        """生成每日数据报告"""
        # 识别爆品
        hot_products = self.analyzer.identify_hot_products(top_n=10)

        # 检测异常
        anomalies = self.analyzer.detect_anomalies()

        # 统计概览
        total_products = len(self.analyzer.logs)
        total_sales = sum(
            entries[0].get("total") or 0
            for entries in self.analyzer.logs.values()
            if entries
        )

        return {
            "report_date": date.today().isoformat(),
            "summary": {
                "total_products": total_products,
                "total_sales": total_sales,
                "hot_products_count": len(hot_products),
                "anomalies_count": len(anomalies)
            },
            "hot_products": hot_products,
            "anomalies": anomalies,
            "recommendations": self._generate_recommendations(hot_products, anomalies)
        }

    def _generate_recommendations(
        self,
        hot_products: List[Dict],
        anomalies: List[Dict]
    ) -> List[str]:
        """生成操作建议"""
        recommendations = []

        # 基于爆品的建议
        if hot_products:
            top_product = hot_products[0]
            recommendations.append(
                f"💎 爆款推荐：{top_product.get('title')} "
                f"(评分: {top_product.get('hot_score')})"
            )

        # 基于异常的建议
        serious_anomalies = [a for a in anomalies if a.get("severity") in ["高", "中"]]
        if serious_anomalies:
            recommendations.append(
                f"⚠️ 需关注：{len(serious_anomalies)} 个商品出现异常情况"
            )

        return recommendations


# 使用示例
if __name__ == "__main__":
    from datetime import date, timedelta

    # 模拟数据
    sample_logs = {
        "product_1": [
            {"date": date.today() - timedelta(days=2), "total": 100, "delta": 10, "want": 20, "view": 500, "title": "商品A"},
            {"date": date.today() - timedelta(days=1), "total": 120, "delta": 20, "want": 30, "view": 600, "title": "商品A"},
            {"date": date.today(), "total": 150, "delta": 30, "want": 40, "view": 700, "title": "商品A"},
        ],
        "product_2": [
            {"date": date.today() - timedelta(days=2), "total": 200, "delta": 5, "want": 10, "view": 1000, "title": "商品B"},
            {"date": date.today() - timedelta(days=1), "total": 210, "delta": 10, "want": 15, "view": 1100, "title": "商品B"},
            {"date": date.today(), "total": 200, "delta": -10, "want": 12, "view": 1000, "title": "商品B"},
        ]
    }

    # 创建分析器
    analyzer = ProductAnalyzer(sample_logs)

    # 识别爆品
    hot_products = analyzer.identify_hot_products(top_n=5)
    print("=== 爆品列表 ===")
    for p in hot_products:
        print(f"{p['title']}: 评分={p['hot_score']}, 销量={p['total_sales']}")

    # 预测销量
    prediction = analyzer.predict_sales("product_1", days_ahead=7)
    if prediction:
        print(f"\n=== 销量预测 (product_1) ===")
        print(f"置信度: {prediction['confidence']}")
        for pred in prediction['predictions']:
            print(f"{pred['date']}: {pred['predicted_sales']} 件")

    # 检测异常
    anomalies = analyzer.detect_anomalies()
    print(f"\n=== 异常检测 (共 {len(anomalies)} 条) ===")
    for a in anomalies:
        print(f"{a['type']}: {a['title']} - {a.get('change_rate', '')}%")

    # 生成报告
    generator = MarketInsightGenerator(analyzer)
    report = generator.generate_daily_report()
    print(f"\n=== 每日报告 ===")
    print(f"商品总数: {report['summary']['total_products']}")
    print(f"总销量: {report['summary']['total_sales']}")
    print(f"建议: {', '.join(report['recommendations'])}")
