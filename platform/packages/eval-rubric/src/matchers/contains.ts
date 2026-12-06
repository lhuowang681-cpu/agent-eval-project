import { normalize } from '../normalize';
import type { MatchResult } from './types';

export const matchContains = (actual: string, expected: string | undefined): MatchResult => {
  if (typeof expected !== 'string')
    throw new Error('Invalid contains rubric: expected answer is required');
  const a = normalize(actual);
  const e = normalize(expected ?? '');
  const passed = a.includes(e);
  return { passed, score: passed ? 1 : 0 };
};
