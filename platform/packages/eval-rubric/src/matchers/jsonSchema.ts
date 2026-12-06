import type { RubricConfig } from '@lobechat/types';
import Ajv from 'ajv';

import type { MatchResult } from './types';

export const matchJsonSchema = (actual: string, config: RubricConfig): MatchResult => {
  const cfg = config as { schema: Record<string, unknown> };
  // Invalid grader configuration must not be hidden by an invalid Agent answer.
  const ajv = new Ajv();
  const validate = ajv.compile(cfg.schema);
  let parsed: unknown;
  try {
    parsed = JSON.parse(actual);
  } catch {
    return { passed: false, reason: 'Output is not valid JSON', score: 0 };
  }
  const valid = validate(parsed);
  return {
    passed: valid,
    reason: valid ? undefined : ajv.errorsText(validate.errors),
    score: valid ? 1 : 0,
  };
};
