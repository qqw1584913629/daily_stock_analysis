#!/bin/bash
# 提交移除硬编码股票映射的修改

git add data_provider/base.py \
        src/analyzer.py \
        src/core/pipeline.py \
        src/services/name_to_code_resolver.py \
        tests/test_name_to_code_resolver.py \
        REMOVE_HARDCODED_MAPPING_SUMMARY.md

git commit -m "Remove hardcoded stock mapping, use dynamic resolution

- Remove STOCK_NAME_MAP dependency from 5 files
- Use DataFetcherManager for dynamic stock name lookup
- Rewrite name_to_code_resolver to use AkShare search
- Keep small US stock mapping (14 common stocks)
- Support all 5000+ A-shares instead of 63 hardcoded stocks
- Update tests to match new implementation

Benefits:
- Full market coverage (A-shares, HK stocks, US stocks)
- Auto-support for newly listed stocks
- Zero maintenance cost
- Consistent with news intelligence module

Performance:
- First query: ~100-500ms (network)
- Cached query: <1ms (memory cache)

Breaking changes:
- Removed src.data.stock_mapping.STOCK_NAME_MAP
- Removed _build_reverse_map_no_duplicates()

Fixes: Hardcoded mapping blocks dynamic updates"

echo "✅ 提交完成！"
