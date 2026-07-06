"""
Industry-Stock knowledge base for quick mapping
"""

from typing import List, Dict, Set
import logging

logger = logging.getLogger(__name__)


class KnowledgeBase:
    """Static knowledge base for industry-stock mapping"""

    # Industry-Stock mapping with keywords
    INDUSTRY_STOCK_MAPPING = {
        "新能源汽车": {
            "keywords": ["新能源汽车", "电动车", "充电桩", "动力电池", "锂电池"],
            "stocks": [
                {"code": "002594", "name": "比亚迪", "weight": 1.0},
                {"code": "300750", "name": "宁德时代", "weight": 1.0},
                {"code": "002460", "name": "赣锋锂业", "weight": 0.8},
                {"code": "300014", "name": "亿纬锂能", "weight": 0.8},
            ],
            "sectors": ["汽车", "电池", "充电设施"],
        },
        "半导体": {
            "keywords": ["半导体", "芯片", "集成电路", "晶圆", "光刻机"],
            "stocks": [
                {"code": "688981", "name": "中芯国际", "weight": 1.0},
                {"code": "603501", "name": "韦尔股份", "weight": 0.9},
                {"code": "688008", "name": "澜起科技", "weight": 0.8},
                {"code": "002371", "name": "北方华创", "weight": 0.9},
            ],
            "sectors": ["半导体", "集成电路", "电子"],
        },
        "白酒": {
            "keywords": ["白酒", "茅台", "五粮液", "酒类"],
            "stocks": [
                {"code": "600519", "name": "贵州茅台", "weight": 1.0},
                {"code": "000858", "name": "五粮液", "weight": 0.9},
                {"code": "000568", "name": "泸州老窖", "weight": 0.8},
                {"code": "002304", "name": "洋河股份", "weight": 0.7},
            ],
            "sectors": ["食品饮料", "白酒"],
        },
        "医药": {
            "keywords": ["医药", "生物医药", "疫苗", "创新药", "CXO"],
            "stocks": [
                {"code": "300015", "name": "爱尔眼科", "weight": 0.9},
                {"code": "300760", "name": "迈瑞医疗", "weight": 1.0},
                {"code": "603259", "name": "药明康德", "weight": 0.9},
                {"code": "000661", "name": "长春高新", "weight": 0.8},
            ],
            "sectors": ["医药生物", "医疗器械"],
        },
        "光伏": {
            "keywords": ["光伏", "太阳能", "硅料", "组件"],
            "stocks": [
                {"code": "601012", "name": "隆基绿能", "weight": 1.0},
                {"code": "688599", "name": "天合光能", "weight": 0.9},
                {"code": "600438", "name": "通威股份", "weight": 0.9},
                {"code": "002459", "name": "晶澳科技", "weight": 0.8},
            ],
            "sectors": ["电力设备", "光伏"],
        },
        "人工智能": {
            "keywords": ["人工智能", "AI", "大模型", "算力", "GPU"],
            "stocks": [
                {"code": "002230", "name": "科大讯飞", "weight": 0.9},
                {"code": "603019", "name": "中科曙光", "weight": 0.8},
                {"code": "002415", "name": "海康威视", "weight": 0.8},
                {"code": "300496", "name": "中科创达", "weight": 0.7},
            ],
            "sectors": ["计算机", "软件"],
        },
        "房地产": {
            "keywords": ["房地产", "地产", "楼市", "住房"],
            "stocks": [
                {"code": "000002", "name": "万科A", "weight": 0.9},
                {"code": "001979", "name": "招商蛇口", "weight": 0.8},
                {"code": "600048", "name": "保利发展", "weight": 0.8},
            ],
            "sectors": ["房地产"],
        },
        "银行": {
            "keywords": ["银行", "存款", "贷款", "利率"],
            "stocks": [
                {"code": "601398", "name": "工商银行", "weight": 1.0},
                {"code": "601939", "name": "建设银行", "weight": 1.0},
                {"code": "600036", "name": "招商银行", "weight": 0.9},
            ],
            "sectors": ["银行"],
        },
        "证券": {
            "keywords": ["证券", "券商", "投行", "IPO"],
            "stocks": [
                {"code": "600030", "name": "中信证券", "weight": 1.0},
                {"code": "601688", "name": "华泰证券", "weight": 0.9},
                {"code": "600999", "name": "招商证券", "weight": 0.8},
            ],
            "sectors": ["非银金融", "证券"],
        },
        "保险": {
            "keywords": ["保险", "寿险", "财险"],
            "stocks": [
                {"code": "601318", "name": "中国平安", "weight": 1.0},
                {"code": "601628", "name": "中国人寿", "weight": 0.9},
                {"code": "601336", "name": "新华保险", "weight": 0.8},
            ],
            "sectors": ["非银金融", "保险"],
        },
    }

    # Sentiment keywords
    POSITIVE_KEYWORDS = [
        "利好",
        "上涨",
        "增长",
        "突破",
        "创新高",
        "盈利",
        "业绩增长",
        "政策支持",
        "补贴",
        "减税",
        "扩产",
        "订单",
        "合作",
        "中标",
    ]

    NEGATIVE_KEYWORDS = [
        "利空",
        "下跌",
        "下滑",
        "亏损",
        "业绩下滑",
        "监管",
        "处罚",
        "调查",
        "违规",
        "裁员",
        "停产",
        "退市",
        "风险",
    ]

    def match_industries(self, text: str) -> List[str]:
        """
        Match industries from text

        Args:
            text: News title or content

        Returns:
            List of matched industry names
        """
        matched = []
        text_lower = text.lower()

        for industry, info in self.INDUSTRY_STOCK_MAPPING.items():
            for keyword in info["keywords"]:
                if keyword.lower() in text_lower:
                    matched.append(industry)
                    break  # One match per industry is enough

        return matched

    def get_related_stocks(self, industries: List[str]) -> List[Dict[str, str]]:
        """
        Get related stocks for given industries

        Args:
            industries: List of industry names

        Returns:
            List of stock dicts with code, name, weight
        """
        stocks = []
        seen_codes = set()

        for industry in industries:
            if industry in self.INDUSTRY_STOCK_MAPPING:
                for stock in self.INDUSTRY_STOCK_MAPPING[industry]["stocks"]:
                    if stock["code"] not in seen_codes:
                        stocks.append(stock)
                        seen_codes.add(stock["code"])

        # Sort by weight descending
        stocks.sort(key=lambda x: x["weight"], reverse=True)
        return stocks

    def detect_sentiment(self, text: str) -> str:
        """
        Detect sentiment from text using keywords

        Args:
            text: News title or content

        Returns:
            "bullish", "bearish", or "neutral"
        """
        text_lower = text.lower()

        positive_count = sum(1 for kw in self.POSITIVE_KEYWORDS if kw in text_lower)
        negative_count = sum(1 for kw in self.NEGATIVE_KEYWORDS if kw in text_lower)

        if positive_count > negative_count:
            return "bullish"
        elif negative_count > positive_count:
            return "bearish"
        else:
            return "neutral"

    def get_all_industries(self) -> List[str]:
        """Get all industry names"""
        return list(self.INDUSTRY_STOCK_MAPPING.keys())

    def get_all_sectors(self) -> Set[str]:
        """Get all unique sector names"""
        sectors = set()
        for info in self.INDUSTRY_STOCK_MAPPING.values():
            sectors.update(info["sectors"])
        return sectors
