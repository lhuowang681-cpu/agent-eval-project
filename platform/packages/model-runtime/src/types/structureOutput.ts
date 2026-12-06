import type { ModelUsage } from '@lobechat/types';

import type { ChatCompletionTool } from './chat';

interface GenerateObjectMessage {
  content: string;
  name?: string;
  role: 'user' | 'system' | 'assistant';
}

export interface GenerateObjectSchema {
  description?: string;
  name: string;
  schema: {
    additionalProperties?: boolean;
    properties: Record<string, any>;
    required?: string[];
    type: 'object';
  };
  strict?: boolean;
}

export interface GenerateObjectPayload {
  messages: GenerateObjectMessage[];
  model: string;
  responseApi?: boolean;
  schema?: GenerateObjectSchema;
  tools?: ChatCompletionTool[];
}

export interface GenerateObjectOptions {
  /** Optional hard output-token ceiling for providers supporting bounded generation. */
  maxOutputTokens?: number;
  /** Disable SDK HTTP retries when an independent caller owns the request budget. */
  disableRetries?: boolean;
  /**
   * response headers
   */
  headers?: Record<string, any>;

  /** Metadata passed to hooks (billing, tracing, etc.) */
  metadata?: Record<string, unknown>;

  onUsage?: (usage: ModelUsage) => void | Promise<void>;

  signal?: AbortSignal;
  /**
   * Structured tracing config consumed by tracing hooks (e.g.
   * `llm_generation_tracing`). Loosely typed here so the runtime stays
   * tracing-agnostic; callers should import `TracingOptions` from
   * `@lobechat/llm-generation-tracing` for the strongly-typed shape.
   */
  tracing?: Record<string, unknown>;
  /**
   * userId for the GenerateObject
   */
  user?: string;
}
