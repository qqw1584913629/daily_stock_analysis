# -*- coding: utf-8 -*-
"""
选股报告生成器
"""

import logging
from typing import List, Dict
from datetime import datetime

logger = logging.getLogger(__name__)


class ReportGenerator:
    """选股报告生成器"""

    def generate_markdown_report(self, results: List[Dict], mode: str = "full") -> str:
        """
        生成Markdown格式报告

        Args:
            results: 选股结果列表
            mode: 模式 (quick/full)

        Returns:
            Markdown格式报告
        """
        if not results:
            return "# 多因子量化选股报告\n\n**无符合条件的股票**"

        report = []
        report.append("# 多因子量化选股报告")
        report.append(f"\n**生成时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        report.append(f"**选股模式**: {'完整分析' if mode == 'full' else '快速扫描'}")
        report.append(f"**选股数量**: {len(results)} 只\n")

        report.append("## 一、综合排名 TOP 30\n")
        report.append("| 排名 | 代码 | 名称 | 综合得分 | 技术 | 基本面 | 资金 | 风险 |")
        report.append("|-----|------|------|---------|------|-------|------|------|")

        for i, r in enumerate(results[:30], 1):
            report.append(
                f"| {i} | {r['code']} | {r['name']} | "
                f"{r['composite_score']:.2f} | "
                f"{r['technical_score']:.1f} | "
                f"{(r.get('fundamental_score') or 0):.1f} | "
                f"{r['capital_score']:.1f} | "
                f"{r.get('risk_score', 0):.1f} |"
            )

        if mode == "full":
            report.append("\n## 二、因子得分明细 (TOP 10)\n")
            for i, r in enumerate(results[:10], 1):
                report.append(f"### {i}. {r['name']} ({r['code']})")
                report.append(f"**综合得分**: {r['composite_score']:.2f} 分\n")
                report.append(f"- **技术面**: {r['technical_score']:.1f}/35")
                report.append(f"- **基本面**: {(r.get('fundamental_score') or 0):.1f}/25")
                report.append(f"- **资金面**: {r['capital_score']:.1f}/20")
                report.append(f"- **风险分**: {r.get('risk_score', 0):.1f}/100")
                if r.get('sector_score') is not None:
                    report.append(f"- **板块/相对强度**: {r.get('sector_score', 0):.1f}/100")
                report.append("")

        report.append("\n## 风险提示")
        report.append("- 本报告仅供参考，不构成投资建议")
        report.append("- 量化模型存在局限性，请结合市场环境判断")
        report.append("- 投资有风险，入市需谨慎\n")

        return "\n".join(report)
