"""
Signal generator - deep analysis and signal generation
"""

import json
import logging
from typing import List, Optional
from datetime import datetime

from src.news_intel.models import NewsItem, NewsSignal
from src.news_intel.knowledge_base import KnowledgeBase
from src.news_intel.llm_limiter import LLMCallLimiter

logger = logging.getLogger(__name__)


class SignalGenerator:
    """Generate trading signals from news using LLM analysis"""

    def __init__(self, config, analyzer, db_manager):
        self.config = config
        self.analyzer = analyzer
        self.db_manager = db_manager
        self.knowledge_base = KnowledgeBase()
        self.confidence_threshold = getattr(config, "news_intel_confidence_threshold", 0.7)

    def generate_batch(
        self, news_items: List[NewsItem], llm_limiter: Optional[LLMCallLimiter] = None
    ) -> List[NewsSignal]:
        """
        Generate signals for a batch of news items

        Args:
            news_items: Filtered news items
            llm_limiter: LLM call limiter (optional)

        Returns:
            List of NewsSignal objects
        """
        signals = []

        for item in news_items:
            # Check LLM limit
            if llm_limiter and not llm_limiter.can_call():
                logger.warning("LLM call limit reached, stopping signal generation")
                break

            try:
                signal = self.generate_single(item, llm_limiter)
                if signal and signal.confidence >= self.confidence_threshold:
                    signals.append(signal)
                    # Save to database
                    self._save_signal(signal)

            except Exception as e:
                logger.error(f"Failed to generate signal for {item.news_id}: {e}")
                continue

        logger.info(f"Generated {len(signals)} signals from {len(news_items)} news items")
        return signals

    def generate_single(
        self, news_item: NewsItem, llm_limiter: Optional[LLMCallLimiter] = None
    ) -> Optional[NewsSignal]:
        """
        Generate signal for a single news item

        Strategy:
        1. Use KnowledgeBase for quick matching
        2. Use LLM for deep analysis
        3. Combine results

        Args:
            news_item: NewsItem
            llm_limiter: LLM call limiter (optional)

        Returns:
            NewsSignal or None
        """
        # Step 1: Quick matching with KnowledgeBase
        kb_industries = self.knowledge_base.match_industries(
            news_item.title + " " + news_item.content
        )
        kb_stocks = self.knowledge_base.get_related_stocks(kb_industries)
        kb_sentiment = self.knowledge_base.detect_sentiment(
            news_item.title + " " + news_item.content
        )

        logger.debug(
            f"KnowledgeBase quick match: industries={kb_industries}, "
            f"stocks={len(kb_stocks)}, sentiment={kb_sentiment}"
        )

        # Step 2: LLM deep analysis
        llm_result = self._llm_analyze(news_item, llm_limiter)

        if not llm_result:
            # Fallback to KnowledgeBase only
            if not kb_industries:
                return None

            return NewsSignal(
                news_id=news_item.news_id,
                title=news_item.title,
                source=news_item.source,
                published_at=news_item.published_at,
                collected_at=news_item.collected_at,
                event_type="行业",
                sentiment=kb_sentiment,
                confidence=0.5,  # Low confidence for KB-only
                affected_sectors=kb_industries,
                affected_stocks=[
                    {"code": s["code"], "name": s["name"], "impact": kb_sentiment}
                    for s in kb_stocks[:5]
                ],
                impact_level="minor",
                time_horizon="short",
                reasoning="基于知识库快速匹配",
            )

        # Step 3: Combine KB and LLM results
        return self._combine_results(news_item, kb_industries, kb_stocks, llm_result)

    def _llm_analyze(
        self, news_item: NewsItem, llm_limiter: Optional[LLMCallLimiter] = None
    ) -> Optional[dict]:
        """
        Use LLM to analyze news

        Args:
            news_item: NewsItem
            llm_limiter: LLM call limiter (optional)

        Returns:
            Analysis result dict or None
        """
        # Check LLM limit
        if llm_limiter and not llm_limiter.increment():
            logger.warning("LLM call limit reached, skipping LLM analysis")
            return None

        prompt = self._build_analysis_prompt(news_item)

        try:
            # Use analyzer's _call_litellm method (which has proper configuration)
            result_text, model_used = self.analyzer._call_litellm(
                prompt=prompt,
                generation_config={"temperature": 0.3}
            )

            # Parse JSON response
            result = json.loads(result_text)

            logger.debug(f"LLM analysis result: {result} (model: {model_used})")
            return result

        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse LLM response as JSON: {e}")
            logger.debug(f"Raw response: {result_text[:200]}")
            return None
        except Exception as e:
            logger.error(f"LLM analysis error: {e}")
            return None

    def _build_analysis_prompt(self, news_item: NewsItem) -> str:
        """Build prompt for LLM analysis"""
        prompt = f"""你是专业的股票分析师。分析以下新闻对股票市场的影响。

【新闻】
标题：{news_item.title}
来源：{news_item.source}
时间：{news_item.published_at.strftime('%Y-%m-%d %H:%M')}
内容：{news_item.content[:500]}

【分析要求】
1. 判断事件类型（政策/财报/行业/突发）
2. 判断市场情绪（bullish/bearish/neutral）
3. 评估置信度（0-1，考虑信息完整性和可靠性）
4. 识别受影响的行业和股票
5. 评估影响程度（major/moderate/minor）
6. 评估时间跨度（short/medium/long）
7. 给出分析理由

【输出格式（JSON）】
{{
  "event_type": "政策",
  "sentiment": "bullish",
  "confidence": 0.85,
  "affected_sectors": ["新能源", "半导体"],
  "affected_stocks": [
    {{"code": "600519", "name": "贵州茅台", "impact": "positive"}},
    {{"code": "000858", "name": "五粮液", "impact": "positive"}}
  ],
  "impact_level": "major",
  "time_horizon": "medium",
  "reasoning": "政策明确支持新能源产业发展，预计相关企业将受益..."
}}

注意：
- affected_stocks 最多返回 10 只股票
- 如果无法确定具体股票，返回空数组
- confidence 要客观评估，不确定时给低分
"""
        return prompt

    def _combine_results(
        self,
        news_item: NewsItem,
        kb_industries: List[str],
        kb_stocks: List[dict],
        llm_result: dict,
    ) -> NewsSignal:
        """
        Combine KnowledgeBase and LLM results

        Args:
            news_item: NewsItem
            kb_industries: Industries from KB
            kb_stocks: Stocks from KB
            llm_result: LLM analysis result

        Returns:
            NewsSignal
        """
        # Merge sectors
        llm_sectors = llm_result.get("affected_sectors", [])
        all_sectors = list(set(kb_industries + llm_sectors))

        # Merge stocks (prefer LLM results)
        llm_stocks = llm_result.get("affected_stocks", [])
        if llm_stocks:
            affected_stocks = llm_stocks[:10]  # Limit to 10
        else:
            # Fallback to KB stocks
            affected_stocks = [
                {
                    "code": s["code"],
                    "name": s["name"],
                    "impact": llm_result.get("sentiment", "neutral"),
                }
                for s in kb_stocks[:10]
            ]

        return NewsSignal(
            news_id=news_item.news_id,
            title=news_item.title,
            source=news_item.source,
            published_at=news_item.published_at,
            collected_at=news_item.collected_at,
            event_type=llm_result.get("event_type", "行业"),
            sentiment=llm_result.get("sentiment", "neutral"),
            confidence=llm_result.get("confidence", 0.5),
            affected_sectors=all_sectors,
            affected_stocks=affected_stocks,
            impact_level=llm_result.get("impact_level", "minor"),
            time_horizon=llm_result.get("time_horizon", "short"),
            reasoning=llm_result.get("reasoning", ""),
        )

    def _save_signal(self, signal: NewsSignal):
        """
        Save signal to database

        Args:
            signal: NewsSignal
        """
        try:
            # Convert to dict for storage
            signal_dict = signal.to_dict()

            # Convert lists/dicts to JSON strings
            signal_dict["affected_sectors"] = json.dumps(
                signal_dict["affected_sectors"], ensure_ascii=False
            )
            signal_dict["affected_stocks"] = json.dumps(
                signal_dict["affected_stocks"], ensure_ascii=False
            )

            # Save to database (will be implemented in storage.py)
            self.db_manager.save_news_signal(signal_dict)

            logger.info(
                f"Saved signal: {signal.news_id} ({signal.sentiment}, "
                f"confidence={signal.confidence:.2f})"
            )

        except Exception as e:
            logger.error(f"Failed to save signal: {e}")
