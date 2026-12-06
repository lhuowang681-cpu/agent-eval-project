import { normalize } from '../normalize';
import type { MatchResult } from './types';

export const matchStartsWith = (actual: string, expected: string | undefined): MatchResult => {
  if (typeof expected !== 'string')
    throw new Error('Invalid starts-with rubric: expected answer is required');
  const a = normalize(actual);
  const e = normalize(expected ?? '');
  const passed = a.startsWith(e);
  return { passed, score: passed ? 1 : 0 };
};
