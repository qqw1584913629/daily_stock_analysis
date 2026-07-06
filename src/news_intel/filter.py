"""
Three-level news filter to control LLM costs
"""

import logging
from typing import List, Optional

from src.news_intel.models import NewsItem
from src.news_intel.llm_limiter import LLMCallLimiter

logger = logging.getLogger(__name__)


class NewsFilter:
    """Three-level filtering system"""

    # Level 1: Keyword blacklist/whitelist
    BLACKLIST_KEYWORDS = [
        "娱乐",
        "体育",
        "足球",
        "篮球",
        "电影",
        "明星",
        "游戏",
        "旅游",
        "美食",
        "时尚",
        "八卦",
    ]

    WHITELIST_KEYWORDS = [
        "政策",
        "财报",
        "业绩",
        "行业",
        "监管",
        "并购",
        "重组",
        "IPO",
        "增发",
        "回购",
        "分红",
        "中标",
        "订单",
        "合作",
        "技术突破",
        "新产品",
        "扩产",
        "减产",
        "涨价",
        "降价",
        "证监会",
        "发改委",
        "央行",
        "财政部",
    ]

    # Source weights for Level 2
    SOURCE_WEIGHTS = {
        "东方财富": 0.8,
        "新浪财经": 0.7,
        "财联社": 0.9,
        "证券时报": 0.9,
        "中国证券报": 0.9,
        "上海证券报": 0.9,
        "证券日报": 0.8,
        "第一财经": 0.8,
        "经济观察报": 0.7,
        "21世纪经济报道": 0.8,
    }

    def __init__(self, config, analyzer=None):
        self.config = config
        self.analyzer = analyzer  # For Level 3 LLM filtering
        self.level2_threshold = getattr(config, "news_intel_level2_threshold", 0.6)

    def filter_all(
        self, news_items: List[NewsItem], llm_limiter: Optional[LLMCallLimiter] = None
    ) -> List[NewsItem]:
        """
        Apply all three levels of filtering

        Args:
            news_items: Raw news items
            llm_limiter: LLM call limiter (optional)

        Returns:
            Filtered news items ready for deep analysis
        """
        if not news_items:
            return []

        logger.info(f"Starting filter with {len(news_items)} news items")

        # Level 1: Keyword filtering
        level1_passed = self.filter_level1(news_items)
        logger.info(
            f"Level 1 (keyword): {len(level1_passed)}/{len(news_items)} passed "
            f"({len(level1_passed)/len(news_items)*100:.1f}%)"
        )

        if not level1_passed:
            return []

        # Level 2: Rule-based scoring
        level2_passed = self.filter_level2(level1_passed)
        logger.info(
            f"Level 2 (rule scoring): {len(level2_passed)}/{len(level1_passed)} passed "
            f"({len(level2_passed)/len(level1_passed)*100:.1f}%)"
        )

        if not level2_passed:
            return []

        # Level 3: LLM batch filtering (optional, if analyzer provided)
        if self.analyzer and llm_limiter:
            level3_passed = self.filter_level3(level2_passed, llm_limiter)
            logger.info(
                f"Level 3 (LLM batch): {len(level3_passed)}/{len(level2_passed)} passed "
                f"({len(level3_passed)/len(level2_passed)*100:.1f}%)"
            )
            return level3_passed
        else:
            logger.info("Level 3 (LLM batch) skipped - no analyzer or limiter provided")
            return level2_passed

    def filter_level1(self, news_items: List[NewsItem]) -> List[NewsItem]:
        """
        Level 1: Keyword blacklist/whitelist filtering

        Strategy:
        - Reject if contains blacklist keywords
        - Accept if contains whitelist keywords
        - Reject others

        Args:
            news_items: Raw news items

        Returns:
            Filtered news items
        """
        passed = []

        for item in news_items:
            text = (item.title + " " + item.content).lower()

            # Check blacklist
            if any(kw in text for kw in self.BLACKLIST_KEYWORDS):
                continue

            # Check whitelist
            if any(kw in text for kw in self.WHITELIST_KEYWORDS):
                passed.append(item)

        return passed

    def filter_level2(self, news_items: List[NewsItem]) -> List[NewsItem]:
        """
        Level 2: Rule-based scoring

        Score = source_weight(0.3) + recency(0.2) + keyword_match(0.3) + content_length(0.2)

        Args:
            news_items: News items from Level 1

        Returns:
            News items with score >= threshold
        """
        scored_items = []

        for item in news_items:
            score = self._calculate_score(item)
            if score >= self.level2_threshold:
                scored_items.append(item)

        return scored_items

    def filter_level3(
        self, news_items: List[NewsItem], llm_limiter: LLMCallLimiter
    ) -> List[NewsItem]:
        """
        Level 3: LLM batch filtering

        Use cheap model (Gemini Flash) to batch filter news

        Args:
            news_items: News items from Level 2
            llm_limiter: LLM call limiter

        Returns:
            News items worth deep analysis
        """
        if not news_items:
            return []

        # Batch process (10-20 items per call)
        batch_size = getattr(self.config, "news_intel_batch_size", 20)
        passed = []

        for i in range(0, len(news_items), batch_size):
            batch = news_items[i : i + batch_size]

            # Check LLM limit
            if not llm_limiter.can_call():
                logger.warning("LLM call limit reached, skipping Level 3 filtering")
                # Return remaining items without filtering
                passed.extend(batch)
                continue

            try:
                # Call LLM for batch filtering
                batch_passed = self._llm_batch_filter(batch, llm_limiter)
                passed.extend(batch_passed)

            except Exception as e:
                logger.error(f"Level 3 LLM filtering failed: {e}")
                # On error, pass through without filtering
                passed.extend(batch)

        return passed

    def _calculate_score(self, item: NewsItem) -> float:
        """
        Calculate rule-based score for Level 2

        Args:
            item: NewsItem

        Returns:
            Score (0-1)
        """
        score = 0.0

        # 1. Source weight (0.3)
        source_weight = self.SOURCE_WEIGHTS.get(item.source, 0.5)
        score += source_weight * 0.3

        # 2. Recency (0.2)
        from datetime import datetime

        age_hours = (datetime.now() - item.published_at).total_seconds() / 3600
        if age_hours < 1:
            recency_score = 1.0
        elif age_hours < 6:
            recency_score = 0.8
        elif age_hours < 24:
            recency_score = 0.6
        else:
            recency_score = 0.3
        score += recency_score * 0.2

        # 3. Keyword match (0.3)
        text = (item.title + " " + item.content).lower()
        keyword_count = sum(1 for kw in self.WHITELIST_KEYWORDS if kw in text)
        keyword_score = min(1.0, keyword_count / 3)  # 3+ keywords = full score
        score += keyword_score * 0.3

        # 4. Content length (0.2)
        content_len = len(item.content)
        if content_len > 500:
            length_score = 1.0
        elif content_len > 200:
            length_score = 0.7
        elif content_len > 100:
            length_score = 0.5
        else:
            length_score = 0.3
        score += length_score * 0.2

        return score

    def _llm_batch_filter(
        self, batch: List[NewsItem], llm_limiter: LLMCallLimiter
    ) -> List[NewsItem]:
        """
        Use LLM to batch filter news items

        Args:
            batch: Batch of news items
            llm_limiter: LLM call limiter

        Returns:
            Filtered news items
        """
        if not self.analyzer:
            return batch

        # Increment LLM counter
        if not llm_limiter.increment():
            logger.warning("LLM call limit reached in batch filter")
            return batch

        # Build prompt
        prompt = self._build_batch_filter_prompt(batch)

        try:
            # Call LLM using analyzer (which has proper configuration)
            if not self.analyzer:
                logger.warning("No analyzer available for Level 3 filtering, passing through")
                return batch

            # Build prompt
            prompt = self._build_batch_filter_prompt(batch)

            # Use analyzer's _call_litellm method
            try:
                result_text, model_used = self.analyzer._call_litellm(
                    prompt=prompt,
                    generation_config={"temperature": 0.3}
                )
            except Exception as e:
                logger.error(f"LLM batch filter error: {e}")
                # On error, pass through all items
                return batch

            # Parse result (expect JSON array of indices)
            import json

            try:
                selected_indices = json.loads(result_text)
            except json.JSONDecodeError:
                logger.warning(f"Failed to parse LLM response as JSON, passing through all items")
                return batch

            # Return selected items
            passed = [batch[i] for i in selected_indices if 0 <= i < len(batch)]

            logger.info(f"LLM batch filter: {len(passed)}/{len(batch)} passed (model: {model_used})")
            return passed

        except Exception as e:
            logger.error(f"LLM batch filter error: {e}")
            # On error, pass through all items
            return batch

    def _build_batch_filter_prompt(self, batch: List[NewsItem]) -> str:
        """Build prompt for batch filtering"""
        news_list = []
        for i, item in enumerate(batch):
            news_list.append(f"{i}. {item.title}")

        prompt = f"""你是专业的股票分析师。以下是 {len(batch)} 条新闻标题，请判断哪些值得深度分析。

【筛选标准】
- 对股票市场有实质影响（政策、财报、行业变化、重大事件）
- 排除：纯宣传、无关紧要的消息

【新闻列表】
{chr(10).join(news_list)}

【输出格式】
返回值得分析的新闻索引（JSON数组），例如：[0, 3, 5]
"""
        return prompt
