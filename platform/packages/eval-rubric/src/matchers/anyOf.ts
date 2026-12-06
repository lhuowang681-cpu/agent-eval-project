import type { RubricConfig } from '@lobechat/types';

import { normalize } from '../normalize';
import type { MatchResult } from './types';

export const matchAnyOf = (actual: string, config: RubricConfig): MatchResult => {
  const cfg = config as { caseSensitive?: boolean; values: string[] };
  const candidates = cfg.values;
  if (
    !Array.isArray(candidates) ||
    candidates.length === 0 ||
    candidates.some((value) => typeof value !== 'string')
  ) {
    throw new Error('Invalid any-of rubric: candidates must be a non-empty array of strings');
  }
  const cs = cfg.caseSensitive ?? false;
  const a = normalize(actual, cs);
  const passed = candidates.some((c) => normalize(c, cs) === a);
  return { passed, score: passed ? 1 : 0 };
};
