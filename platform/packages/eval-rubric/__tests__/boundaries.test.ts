import type { EvalBenchmarkRubric } from '@lobechat/types';
import { describe, expect, it } from 'vitest';

import { evaluate } from '../src';
import { matchNumeric } from '../src/matchers/numeric';
import { matchRegex } from '../src/matchers/regex';
import { matchContains } from '../src/matchers/contains';
import { matchEquals } from '../src/matchers/equals';
import { matchStartsWith } from '../src/matchers/startsWith';
import { matchEndsWith } from '../src/matchers/endsWith';
import { matchLevenshtein } from '../src/matchers/levenshtein';
import { matchAnyOf } from '../src/matchers/anyOf';
import { matchJsonSchema } from '../src/matchers/jsonSchema';

const rubric: EvalBenchmarkRubric = {
  config: { value: '' },
  id: 'exact',
  name: 'Exact',
  type: 'equals',
  weight: 1,
};

describe('scoring input boundaries', () => {
  it.each([[], ['answer', 1], 'answer', null].map((values) => ({ values })))(
    'rejects invalid any-of candidates $values',
    ({ values }) => {
      expect(() => matchAnyOf('answer', { values } as any)).toThrow(/any-of.*non-empty.*strings/i);
    },
  );
  it('reports missing schema configuration before judging malformed output', () => {
    expect(() => matchJsonSchema('not JSON', {} as any)).toThrow();
    expect(matchJsonSchema('not JSON', { schema: {} }).score).toBe(0);
  });
  it('reports an unsupported rubric as a grader configuration error', async () => {
    await expect(
      evaluate({
        actual: 'answer',
        rubrics: [{ ...rubric, type: 'javascript' }],
        testCase: { input: 'question', expected: 'answer' },
      }),
    ).rejects.toThrow(/Unsupported rubric type/i);
  });
  it('rejects invalid per-rubric threshold before invoking a Judge', async () => {
    const generateObject = () => {
      throw new Error('Judge must not be invoked');
    };
    await expect(
      evaluate(
        {
          actual: 'answer',
          rubrics: [
            { ...rubric, type: 'llm-rubric', threshold: Infinity, config: { model: 'mock' } },
          ],
          testCase: { input: 'question' },
        },
        { matchContext: { generateObject } },
      ),
    ).rejects.toThrow(/rubric threshold/i);
  });
  it('rejects missing Levenshtein reference while retaining an explicit empty answer', () => {
    expect(() => matchLevenshtein('', undefined, { threshold: 0.8, value: '' })).toThrow(
      /expected.*required/i,
    );
    expect(matchLevenshtein('', '', { threshold: 0.8, value: '' }).score).toBe(1);
    expect(matchLevenshtein('abc', 'xyz', { threshold: 0.8, value: 'xyz' }).score).toBe(0);
  });
  it.each([Number.POSITIVE_INFINITY, Number.NaN, -1, 1.1])(
    'rejects invalid similarity threshold %s',
    (threshold) => {
      expect(() => matchLevenshtein('answer', 'answer', { threshold, value: 'answer' })).toThrow(
        /threshold/i,
      );
    },
  );
  it.each([matchContains, matchEquals, matchStartsWith, matchEndsWith])(
    'rejects a missing expected answer instead of granting a vacuous match',
    (matcher) => {
      expect(() => matcher('arbitrary wrong answer', undefined)).toThrow(/expected.*required/i);
      expect(matcher('wrong', 'right').score).toBe(0);
    },
  );
  it('retains explicitly configured empty expected strings', () => {
    expect(matchContains('answer', '').score).toBe(1);
    expect(matchEquals('', '').score).toBe(1);
  });
  it.each([Number.POSITIVE_INFINITY, Number.NaN, -1])(
    'rejects numeric tolerance %s',
    (tolerance) => {
      expect(() => matchNumeric('999', '1', { value: 1, tolerance })).toThrow(/tolerance/i);
    },
  );
  it('requires a finite numeric target before judging an answer', () => {
    expect(() => matchNumeric('123', undefined, {} as { value: number })).toThrow(
      /expected value/i,
    );
    expect(() => matchNumeric('not a number', 'unknown', { value: 1 })).toThrow(/expected value/i);
    expect(matchNumeric('123', undefined, { value: 123 }).score).toBe(1);
    expect(matchNumeric('not a number', '123', { value: 123 }).score).toBe(0);
  });
  it.each(['[]', '[42]', '[null]', '["ok", {}]'])(
    'rejects invalid expected candidates %s',
    async (expected: string) => {
      await expect(
        evaluate({ actual: 'ok', rubrics: [rubric], testCase: { input: 'question', expected } }),
      ).rejects.toThrow(/expected.*non-empty.*strings/i);
    },
  );

  it.each([-1, Number.NaN, Number.POSITIVE_INFINITY])(
    'rejects invalid weight %s instead of producing an unbounded score',
    async (weight: number) => {
      await expect(
        evaluate({
          actual: 'ok',
          rubrics: [
            { ...rubric, weight },
            { ...rubric, id: 'other', weight: 2 },
          ],
          testCase: { input: '?', expected: 'ok' },
        }),
      ).rejects.toThrow(/weight/i);
    },
  );

  it('rejects a configuration with no positive weight', async () => {
    await expect(
      evaluate({
        actual: 'ok',
        rubrics: [{ ...rubric, weight: 0 }],
        testCase: { input: '?', expected: 'ok' },
      }),
    ).rejects.toThrow(/weight/i);
  });

  it.each([-0.1, 1.1, Number.NaN, Number.POSITIVE_INFINITY])(
    'rejects invalid pass threshold %s',
    async (passThreshold: number) => {
      await expect(
        evaluate(
          { actual: 'ok', rubrics: [rubric], testCase: { input: '?', expected: 'ok' } },
          { passThreshold },
        ),
      ).rejects.toThrow(/threshold/i);
    },
  );

  it('allows zero-weight rubrics alongside a positive weight', async () => {
    const result = await evaluate({
      actual: 'ok',
      rubrics: [
        { ...rubric, weight: 0 },
        { ...rubric, id: 'other', weight: 2 },
      ],
      testCase: { input: '?', expected: 'ok' },
    });
    expect(result.score).toBe(1);
  });

  it('reports an invalid regular expression as a configuration error', () => {
    expect(() => matchRegex('answer', { pattern: '[' })).toThrow(/invalid.*regex/i);
  });

  it.each([
    ['1e3', '1000'],
    ['-2.5E-2', '-0.025'],
    ['The answer is +1.2e+3 units.', '1200'],
    ['$1,234.50', '1234.5'],
    ['.5', '0.5'],
  ])('preserves numeric meaning of %s', (actual: string, expected: string) => {
    expect(matchNumeric(actual, expected, { value: 0 }).passed).toBe(true);
  });

  it('does not turn 1e3 into 13', () => {
    expect(matchNumeric('1e3', '13', { value: 0 }).passed).toBe(false);
  });

  it('does not concatenate unrelated numbers', () => {
    expect(matchNumeric('1 and 3', '13', { value: 0 }).passed).toBe(false);
  });
});
