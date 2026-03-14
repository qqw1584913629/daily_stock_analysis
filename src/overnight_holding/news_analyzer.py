# -*- coding: utf-8 -*-
"""
===================================
News Analyzer - 新闻情绪分析器
===================================

对候选股票进行新闻搜索和情绪分析，包括：
- 搜索最近N天的相关新闻
- 使用LLM分析新闻情绪
- 提取关键信息和风险警告
- 缓存分析结果
"""

import logging
import json
import time
from typing import Optional, List, Dict, Any
from dataclasses import dataclass
from datetime import datetime

logger = logging.getLogger(__name__)


@dataclass
class NewsAnalysisResult:
    """News analysis result"""
    sentiment_score: float  # 0-100, 50=neutral
    sentiment: str  # 正面/中性/负面
    news_count: int
    key_points: List[str]
    risk_warnings: List[str]
    search_success: bool = True

    def __post_init__(self):
        if self.key_points is None:
            self.key_points = []
        if self.risk_warnings is None:
            self.risk_warnings = []


class NewsAnalyzer:
    """
    News analyzer for overnight holding strategy

    Features:
    1. Search recent news (configurable days)
    2. LLM-based sentiment analysis
    3. Extract key points and risk warnings
    4. Cache results to avoid redundant API calls
    """

    def __init__(self, config=None):
        """
        Initialize news analyzer

        Args:
            config: Configuration object
        """
        from src.config import get_config
        self.config = config or get_config()

        # Load news analysis parameters
        self.enabled = getattr(self.config, 'overnight_news_enabled', True)
        self.max_news = getattr(self.config, 'overnight_news_max', 5)
        self.max_age_days = getattr(self.config, 'overnight_news_max_age_days', 3)

        # Initialize search service
        self.search_service = None
        if self.enabled:
            self._init_search_service()

        # Initialize LLM client
        self.llm_client = None
        if self.enabled:
            self._init_llm_client()

        # Cache: {code: (timestamp, NewsAnalysisResult)}
        self._cache: Dict[str, tuple] = {}
        self._cache_ttl = 3600  # 1 hour

        logger.info(f"News analyzer initialized: enabled={self.enabled}, "
                    f"max_news={self.max_news}, max_age_days={self.max_age_days}")

    def _init_search_service(self):
        """Initialize search service"""
        try:
            from src.search_service import SearchService

            # Get API keys from config
            tavily_keys = getattr(self.config, 'tavily_api_keys', [])
            serpapi_keys = getattr(self.config, 'serpapi_api_keys', [])
            bocha_keys = getattr(self.config, 'bocha_api_keys', [])
            brave_keys = getattr(self.config, 'brave_api_keys', [])

            self.search_service = SearchService(
                bocha_keys=bocha_keys,
                tavily_keys=tavily_keys,
                brave_keys=brave_keys,
                serpapi_keys=serpapi_keys,
                news_max_age_days=self.max_age_days,
                news_max_results=self.max_news,
            )

            logger.info("Search service initialized successfully")

        except Exception as e:
            logger.warning(f"Failed to initialize search service: {e}")
            self.search_service = None

    def _init_llm_client(self):
        """Initialize LLM client"""
        try:
            from litellm import Router
            from src.config import get_config

            config = get_config()

            # Get model list from config
            model_list = getattr(config, 'litellm_model_list', [])

            if not model_list:
                logger.warning("No LLM models configured in litellm_model_list")
                self.llm_client = None
                return

            # Create Router with model list
            self.llm_client = Router(
                model_list=model_list,
                timeout=60,
                num_retries=2,
            )

            logger.info("LLM client initialized successfully")

        except Exception as e:
            logger.warning(f"Failed to initialize LLM client: {e}")
            self.llm_client = None

    def analyze(self, code: str, name: str) -> Optional[NewsAnalysisResult]:
        """
        Analyze news sentiment for a stock

        Args:
            code: Stock code
            name: Stock name

        Returns:
            NewsAnalysisResult or None if analysis fails
        """
        if not self.enabled:
            logger.debug("News analysis disabled")
            return None

        # Check cache
        cached = self._get_from_cache(code)
        if cached is not None:
            logger.debug(f"News analysis cache hit: {name}({code})")
            return cached

        # Check dependencies
        if self.search_service is None:
            logger.debug("Search service not available")
            return None

        if self.llm_client is None:
            logger.debug("LLM client not available")
            return None

        try:
            # Step 1: Search news
            query = f"{name} {code} 股票"
            search_response = self.search_service.search(
                query=query,
                max_results=self.max_news,
                days=self.max_age_days
            )

            if not search_response.success or not search_response.results:
                logger.debug(f"No news found for {name}({code})")
                result = NewsAnalysisResult(
                    sentiment_score=50.0,
                    sentiment='中性',
                    news_count=0,
                    key_points=[],
                    risk_warnings=[],
                    search_success=False
                )
                self._save_to_cache(code, result)
                return result

            # Step 2: Build LLM prompt
            news_context = self._build_news_context(search_response.results)
            prompt = self._build_analysis_prompt(name, code, news_context)

            # Step 3: Call LLM for sentiment analysis
            llm_response = self._call_llm(prompt)

            if llm_response is None:
                logger.debug(f"LLM analysis failed for {name}({code})")
                return None

            # Step 4: Parse LLM response
            result = self._parse_llm_response(llm_response, len(search_response.results))

            # Cache result
            self._save_to_cache(code, result)

            logger.info(f"News analysis completed: {name}({code}), "
                        f"sentiment={result.sentiment}, score={result.sentiment_score:.1f}, "
                        f"news_count={result.news_count}")

            return result

        except Exception as e:
            logger.warning(f"News analysis failed for {name}({code}): {e}")
            return None

    def _build_news_context(self, results: List) -> str:
        """
        Build news context from search results

        Args:
            results: List of SearchResult objects

        Returns:
            Formatted news context string
        """
        lines = []
        for i, result in enumerate(results, 1):
            date_str = f" ({result.published_date})" if result.published_date else ""
            lines.append(f"{i}. 【{result.source}】{result.title}{date_str}")
            lines.append(f"   {result.snippet}")
            lines.append("")

        return "\n".join(lines)

    def _build_analysis_prompt(self, name: str, code: str, news_context: str) -> str:
        """
        Build LLM analysis prompt

        Args:
            name: Stock name
            code: Stock code
            news_context: News context string

        Returns:
            Prompt string
        """
        prompt = f"""你是一位专业的股票新闻分析师，请分析以下关于 {name}({code}) 的最新新闻，并给出情绪评分和关键信息。

【新闻内容】
{news_context}

【分析要求】
1. 情绪评分（sentiment_score）：0-100分，50分为中性
   - 0-30分：负面（重大利空、业绩暴雷、监管处罚等）
   - 30-45分：偏负面（业绩下滑、市场担忧等）
   - 45-55分：中性（常规新闻、无明显影响）
   - 55-70分：偏正面（业绩增长、新订单、政策利好等）
   - 70-100分：正面（重大利好、业绩超预期、行业爆发等）

2. 情绪标签（sentiment）：正面/中性/负面

3. 关键要点（key_points）：提取3-5个最重要的信息点，每条不超过30字

4. 风险警告（risk_warnings）：如果存在风险因素，列出1-3条，每条不超过30字；如无风险则返回空数组

【输出格式】
请严格按照以下JSON格式输出，不要添加任何其他内容：
{{
  "sentiment_score": 65.0,
  "sentiment": "偏正面",
  "key_points": [
    "Q3营收同比增长25%",
    "新产品订单饱满",
    "行业景气度提升"
  ],
  "risk_warnings": [
    "原材料成本上涨压力"
  ]
}}

现在开始分析："""

        return prompt

    def _call_llm(self, prompt: str) -> Optional[str]:
        """
        Call LLM for analysis

        Args:
            prompt: Analysis prompt

        Returns:
            LLM response text or None if call fails
        """
        try:
            messages = [{"role": "user", "content": prompt}]

            response = self.llm_client.chat(
                messages=messages,
                temperature=0.3,  # Lower temperature for more consistent output
                max_tokens=500,
            )

            if response and response.choices:
                return response.choices[0].message.content

            return None

        except Exception as e:
            logger.debug(f"LLM call failed: {e}")
            return None

    def _parse_llm_response(self, response_text: str, news_count: int) -> NewsAnalysisResult:
        """
        Parse LLM response to NewsAnalysisResult

        Args:
            response_text: LLM response text
            news_count: Number of news articles analyzed

        Returns:
            NewsAnalysisResult object
        """
        try:
            # Try to extract JSON from response
            response_text = response_text.strip()

            # Remove markdown code blocks if present
            if response_text.startswith("```"):
                lines = response_text.split("\n")
                response_text = "\n".join(lines[1:-1])

            # Parse JSON
            data = json.loads(response_text)

            sentiment_score = float(data.get('sentiment_score', 50.0))
            sentiment = data.get('sentiment', '中性')
            key_points = data.get('key_points', [])
            risk_warnings = data.get('risk_warnings', [])

            # Validate sentiment_score range
            sentiment_score = max(0.0, min(100.0, sentiment_score))

            # Ensure lists
            if not isinstance(key_points, list):
                key_points = []
            if not isinstance(risk_warnings, list):
                risk_warnings = []

            return NewsAnalysisResult(
                sentiment_score=sentiment_score,
                sentiment=sentiment,
                news_count=news_count,
                key_points=key_points,
                risk_warnings=risk_warnings,
                search_success=True
            )

        except Exception as e:
            logger.debug(f"Failed to parse LLM response: {e}")
            logger.debug(f"Response text: {response_text[:200]}")

            # Return default neutral result
            return NewsAnalysisResult(
                sentiment_score=50.0,
                sentiment='中性',
                news_count=news_count,
                key_points=[],
                risk_warnings=[],
                search_success=True
            )

    def _get_from_cache(self, code: str) -> Optional[NewsAnalysisResult]:
        """
        Get cached analysis result

        Args:
            code: Stock code

        Returns:
            Cached NewsAnalysisResult or None
        """
        if code not in self._cache:
            return None

        timestamp, result = self._cache[code]
        age = time.time() - timestamp

        if age > self._cache_ttl:
            # Cache expired
            del self._cache[code]
            return None

        return result

    def _save_to_cache(self, code: str, result: NewsAnalysisResult):
        """
        Save analysis result to cache

        Args:
            code: Stock code
            result: NewsAnalysisResult object
        """
        self._cache[code] = (time.time(), result)

        # Clean up old cache entries (keep last 100)
        if len(self._cache) > 100:
            # Remove oldest entries
            sorted_items = sorted(self._cache.items(), key=lambda x: x[1][0])
            for code_to_remove, _ in sorted_items[:20]:
                del self._cache[code_to_remove]


if __name__ == "__main__":
    # Test code
    import sys
    import os
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

    from src.logging_config import setup_logging
    setup_logging(log_prefix="news_analyzer_test", debug=True)

    analyzer = NewsAnalyzer()

    print("\n=== News Analysis Test ===")
    print(f"Enabled: {analyzer.enabled}")
    print(f"Search service available: {analyzer.search_service is not None}")
    print(f"LLM client available: {analyzer.llm_client is not None}")

    if analyzer.enabled and analyzer.search_service and analyzer.llm_client:
        # Test with a real stock
        result = analyzer.analyze('600519', '贵州茅台')

        if result:
            print(f"\nAnalysis Result:")
            print(f"  Sentiment: {result.sentiment}")
            print(f"  Score: {result.sentiment_score:.1f}")
            print(f"  News count: {result.news_count}")
            print(f"  Key points: {result.key_points}")
            print(f"  Risk warnings: {result.risk_warnings}")
        else:
            print("\nAnalysis failed")
    else:
        print("\nSkipping test (dependencies not available)")
