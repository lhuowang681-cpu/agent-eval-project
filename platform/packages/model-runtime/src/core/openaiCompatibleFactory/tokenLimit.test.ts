// @vitest-environment node
import { ModelProvider } from 'model-bank';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { GenerateObjectPayload } from '../../types';
import { createOpenAICompatibleRuntime } from './index';

afterEach(() => {
  vi.restoreAllMocks();
});

function setup(mode: 'schema' | 'responses' | 'fallback' | 'tools-chat' | 'tools-responses') {
  const Runtime = createOpenAICompatibleRuntime({
    provider: ModelProvider.OpenAI,
    generateObject: {
      useToolsCalling: mode === 'fallback',
      useResponse: mode === 'responses' || mode === 'tools-responses',
    },
  });
  const forbiddenFetch = vi.fn(async () => {
    throw new Error('NETWORK_FORBIDDEN');
  });
  const runtime = new Runtime({ apiKey: 'unused-test-key', fetch: forbiddenFetch });
  const chat = vi.spyOn(runtime['client'].chat.completions, 'create').mockResolvedValue({
    id: 'fixture',
    model: 'fixture',
    object: 'chat.completion',
    created: 0,
    choices: [
      {
        index: 0,
        finish_reason: 'stop',
        logprobs: null,
        message: {
          role: 'assistant',
          content: '{"ok":true}',
          refusal: null,
          tool_calls: [
            {
              id: 'tool',
              type: 'function',
              function: { name: 'bounded', arguments: '{"ok":true}' },
            },
          ],
        },
      },
    ],
  } as Awaited<ReturnType<(typeof runtime)['client']['chat']['completions']['create']>>);
  const responses = vi.spyOn(runtime['client'].responses, 'create').mockResolvedValue({
    output_text: '{"ok":true}',
    output: [{ type: 'function_call', name: 'bounded', arguments: '{"ok":true}' }],
  } as Awaited<ReturnType<(typeof runtime)['client']['responses']['create']>>);
  const payload: GenerateObjectPayload = {
    model: 'fixture',
    messages: [{ role: 'user', content: 'fixture' }],
    schema: {
      name: 'bounded',
      schema: { type: 'object', properties: { ok: { type: 'boolean' } } },
    },
  };
  if (mode.startsWith('tools-')) {
    delete payload.schema;
    payload.tools = [
      {
        type: 'function',
        function: {
          name: 'bounded',
          parameters: { type: 'object', properties: { ok: { type: 'boolean' } } },
        },
      },
    ];
  }
  return { runtime, forbiddenFetch, chat, responses, payload };
}

describe('optional structured-output token/request ceilings', () => {
  it.each(['schema', 'fallback', 'tools-chat'] as const)(
    'puts a hard chat token ceiling on %s payloads',
    async (mode) => {
      const { runtime, payload, chat, forbiddenFetch } = setup(mode);
      await runtime.generateObject(payload, { maxOutputTokens: 123, disableRetries: true });
      expect(chat).toHaveBeenCalledWith(
        expect.objectContaining({ max_tokens: 123 }),
        expect.objectContaining({ maxRetries: 0 }),
      );
      expect(forbiddenFetch).not.toHaveBeenCalled();
    },
  );
  it.each(['responses', 'tools-responses'] as const)(
    'puts a hard Responses ceiling on %s payloads',
    async (mode) => {
      const { runtime, payload, responses, forbiddenFetch } = setup(mode);
      await runtime.generateObject(payload, { maxOutputTokens: 123, disableRetries: true });
      expect(responses).toHaveBeenCalledWith(
        expect.objectContaining({ max_output_tokens: 123 }),
        expect.objectContaining({ maxRetries: 0 }),
      );
      expect(forbiddenFetch).not.toHaveBeenCalled();
    },
  );
  it('does not alter ordinary calls when ceilings are omitted', async () => {
    const { runtime, payload, chat } = setup('schema');
    await runtime.generateObject(payload);
    const [body, options] = chat.mock.calls[0];
    expect(body).not.toHaveProperty('max_tokens');
    expect(options).not.toHaveProperty('maxRetries');
  });
  it.each([0, -1, 1.1, Number.NaN, 100001])(
    'rejects invalid token ceiling %s before the mocked SDK boundary',
    async (maxOutputTokens) => {
      const { runtime, payload, chat, responses, forbiddenFetch } = setup('schema');
      await expect(runtime.generateObject(payload, { maxOutputTokens })).rejects.toThrow(
        'maxOutputTokens',
      );
      expect(chat).not.toHaveBeenCalled();
      expect(responses).not.toHaveBeenCalled();
      expect(forbiddenFetch).not.toHaveBeenCalled();
    },
  );
});
