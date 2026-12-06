import { normalize } from '../normalize';
import type { MatchResult } from './types';

export const matchEquals = (actual: string, expected: string | undefined): MatchResult => {
  if (typeof expected !== 'string')
    throw new Error('Invalid equals rubric: expected answer is required');
  const a = normalize(actual);
  const e = normalize(expected ?? '');
  const passed = a === e;
  return { passed, score: passed ? 1 : 0 };
};
