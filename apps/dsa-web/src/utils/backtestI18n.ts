/**
 * Backtest i18n utilities for Chinese localization
 * Translates backend enum values to Chinese display text
 */

// ============ Outcome Translation ============

const OUTCOME_ZH: Record<string, string> = {
  win: '胜',
  loss: '负',
  neutral: '中性',
};

export function getOutcomeZh(outcome?: string): string {
  if (!outcome) return '--';
  return OUTCOME_ZH[outcome] || outcome;
}

// ============ Direction Translation ============

const DIRECTION_ZH: Record<string, string> = {
  up: '看涨',
  down: '看跌',
  not_down: '不看跌',
  flat: '观望',
};

export function getDirectionZh(direction?: string): string {
  if (!direction) return '--';
  return DIRECTION_ZH[direction] || direction;
}

// ============ Evaluation Status Translation ============

const EVAL_STATUS_ZH: Record<string, string> = {
  completed: '完成',
  insufficient_data: '数据不足',
  error: '错误',
};

export function getEvalStatusZh(status?: string): string {
  if (!status) return '--';
  return EVAL_STATUS_ZH[status] || status;
}
