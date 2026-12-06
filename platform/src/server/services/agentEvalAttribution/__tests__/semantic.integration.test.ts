import { afterEach, describe, expect, it, vi } from 'vitest';

import { diagnosticFixture, trajectoryFixture } from './fixtures';
import { runPython } from '../python';
import { digest, validateDiagnostic } from '../contracts';
import type { SemanticCandidate, Trajectory } from '../contracts';
import {
  addSemanticObservations,
  createSemanticGenerator,
  DISABLED_SEMANTIC_CONFIG,
  resolveSemanticConfig,
  semanticConfigDigest,
  validateSemanticCandidate,
  withSemanticRevision,
} from '../semantic';
import type { SemanticConfig, SemanticGenerate } from '../semantic';

const executable = process.env.EVAL_ATTRIBUTION_PYTHON ?? 'python';
const config: SemanticConfig = {
  ...DISABLED_SEMANTIC_CONFIG,
  enabled: true,
  provider: 'openai',
  model: 'offline-fixture',
  maxRequestsPerJob: 1,
};
afterEach(() => {
  vi.unstubAllEnvs();
  vi.restoreAllMocks();
});

function input(): Trajectory {
  const t = trajectoryFixture();
  t.nodes[0].role = 'user';
  t.nodes[0].content = '{"parameterConstraints":{"year":{"allowed":[2025],"closed":true}}}';
  t.nodes[1].arguments = '{"orderId":"A1","year":2025}';
  t.nodes[2].content = '{"success":true,"data":{"orderId":"A1","status":"pending"}}';
  t.nodes.push({
    ...t.nodes[0],
    id: 'answer',
    messageId: 'answer',
    sourcePointer: 'messages/answer',
    role: 'assistant',
    sequence: 3,
    content: '{"orderId":"A1","status":"shipped"}',
  });
  t.coverage.complete = false;
  t.coverage.warnings = ['provider_missing'];
  t.inputDigest = digest({ ...t, inputDigest: undefined });
  return t;
}
function proposal(t: Trajectory): SemanticCandidate {
  return {
    schemaVersion: 1,
    scope: structuredClone(t.scope),
    inputDigest: t.inputDigest,
    decision: 'candidates',
    observations: [
      {
        id: 's1',
        category: 'answer_tool_mismatch',
        claimLevel: 'observation',
        summary: 'Untrusted model explanation',
        comparison: { key: 'status', expected: 'pending', actual: 'shipped' },
        evidenceRefs: [
          { nodeId: t.nodes[2].id, field: 'content', quote: t.nodes[2].content },
          { nodeId: 'answer', field: 'content', quote: t.nodes[3].content },
        ],
      },
    ],
  };
}
async function base(t: Trajectory) {
  vi.stubEnv('EVAL_ATTRIBUTION_REVIEW_ENGINE', 'five_dimensions');
  return runPython(t, { executable });
}

describe('formal semantic module, in-memory generators only', () => {
  it('is disabled by default with zero generator/reservation activity', async () => {
    vi.stubEnv('EVAL_ATTRIBUTION_SEMANTIC_ENABLED', undefined);
    expect(resolveSemanticConfig().enabled).toBe(false);
    const t = input(),
      b = diagnosticFixture(t),
      generate = vi.fn<SemanticGenerate>(),
      reserve = vi.fn();
    expect(await addSemanticObservations(t, b, DISABLED_SEMANTIC_CONFIG, generate, reserve)).toBe(
      b,
    );
    expect(generate).not.toHaveBeenCalled();
    expect(reserve).not.toHaveBeenCalled();
  });
  it('merges a reviewed semantic fact into the same ledger and deduplicates an existing fact without altering the base', async () => {
    const t = input(),
      before = structuredClone(t),
      b = await base(t);
    const beforeBase = structuredClone(b);
    const generate = vi.fn<SemanticGenerate>().mockResolvedValue({ candidate: proposal(t) });
    const out = await addSemanticObservations(t, b, config, generate, async () => true, {
      executable,
    });
    expect(out.semanticExecution?.status).toBe('completed');
    expect(out.observations).toHaveLength(1);
    expect(out.observations[0]).toMatchObject({
      category: 'answer_tool_mismatch',
      nodeId: 'answer',
      moduleId: null,
      comparison: { key: 'status' },
    });
    expect(out.audit?.reviews[0]).toMatchObject({
      localSupport: 'supported',
      causalSupport: 'insufficient',
      global: t.coverage,
    });
    expect(validateDiagnostic(out, t)).toEqual(out);
    expect(t).toEqual(before);
    expect(b).toEqual(beforeBase);
    expect(generate).toHaveBeenCalledTimes(1);
  }, 20000);
  it('requires five_dimensions instead of mixing unreviewed legacy output', async () => {
    const t = input();
    await expect(
      addSemanticObservations(t, diagnosticFixture(t), config, vi.fn(), async () => true),
    ).rejects.toMatchObject({ code: 'semantic_requires_five_dimensions' });
  });
  it('cannot pass new categories through the audit-free legacy compatibility branch', () => {
    const t = input(),
      b = diagnosticFixture(t);
    b.diagnosis.category = 'answer_tool_mismatch';
    expect(() => validateDiagnostic(b, t)).toThrow(
      expect.objectContaining({ code: 'unaudited_observation' }),
    );
    const status = diagnosticFixture(t);
    status.semanticExecution = {
      status: 'completed',
      provider: 'openai',
      model: 'fixture',
      promptVersion: 'fixture',
      configDigest: 'fixture',
      attempts: 1,
      latencyMs: 0,
      usage: null,
    };
    expect(() => validateDiagnostic(status, t)).toThrow(
      expect.objectContaining({ code: 'unaudited_observation' }),
    );
    const coarse = diagnosticFixture(t);
    coarse.diagnosis.category = 'observed_execution_failure';
    expect(() => validateDiagnostic(coarse, t)).toThrow(
      expect.objectContaining({ code: 'unaudited_observation' }),
    );
    const old = diagnosticFixture(t);
    old.diagnosis.category = 'external_transport';
    expect(validateDiagnostic(old, t)).toEqual(old);
  });
  it('unions different valid excerpts of the same bounded fact while retaining both audit entries', async () => {
    const t = input(),
      b = await base(t),
      candidate = proposal(t);
    candidate.observations[0].evidenceRefs[0].quote = 'pending';
    candidate.observations[0].evidenceRefs[1].quote = 'shipped';
    const out = await addSemanticObservations(
      t,
      b,
      config,
      async () => ({ candidate }),
      async () => true,
      { executable },
    );
    expect(out.semanticExecution?.status).toBe('completed');
    expect(out.observations).toHaveLength(1);
    expect(out.observations[0].evidenceRefs.map((r) => r.quote)).toEqual(
      expect.arrayContaining(['pending', 'shipped', t.nodes[2].content, t.nodes[3].content]),
    );
    expect(out.audit?.reviews).toHaveLength((b.audit?.reviews.length ?? 0) + 1);
    expect(validateDiagnostic(out, t)).toEqual(out);
  }, 20000);
  it('does not invoke the generator when the persisted reservation was consumed', async () => {
    const t = input(),
      b = await base(t),
      generate = vi.fn<SemanticGenerate>();
    const out = await addSemanticObservations(t, b, config, generate, async () => false, {
      executable,
    });
    expect(out.semanticExecution?.status).toBe('budget_exhausted');
    expect(out.observations).toEqual(b.observations);
    expect(generate).not.toHaveBeenCalled();
  }, 20000);
  it('contains provider errors without persisting messages or corrupting the base', async () => {
    const t = input(),
      b = await base(t);
    const error = new Error('secret-provider-body');
    const out = await addSemanticObservations(
      t,
      b,
      config,
      async () => {
        throw error;
      },
      async () => true,
      { executable },
    );
    expect(out.semanticExecution).toMatchObject({
      status: 'error',
      errorCode: 'semantic_provider_or_structure',
    });
    expect(JSON.stringify(out)).not.toContain('secret-provider-body');
    expect(out.observations).toEqual(b.observations);
  }, 20000);
  it('drops late output after timeout and does not mutate the returned result', async () => {
    const t = input(),
      b = await base(t);
    let complete: ((v: { candidate: SemanticCandidate }) => void) | undefined;
    const generate: SemanticGenerate = () =>
      new Promise((resolve) => {
        complete = resolve;
      });
    const out = await addSemanticObservations(
      t,
      b,
      { ...config, timeoutMs: 100 },
      generate,
      async () => true,
      { executable },
    );
    expect(out.semanticExecution?.errorCode).toBe('semantic_timeout');
    const snapshot = structuredClone(out);
    complete!({ candidate: proposal(t) });
    await Promise.resolve();
    await Promise.resolve();
    expect(out).toEqual(snapshot);
  }, 20000);
  it.each(['empty', 'identity', 'duplicate'] as const)(
    'rejects %s structured output without touching the base observations',
    async (kind) => {
      const t = input(),
        b = await base(t),
        candidate = proposal(t);
      if (kind === 'identity') candidate.inputDigest = 'foreign';
      if (kind === 'duplicate')
        candidate.observations.push(structuredClone(candidate.observations[0]));
      const out = await addSemanticObservations(
        t,
        b,
        config,
        async () => ({ candidate: kind === 'empty' ? '' : candidate }),
        async () => true,
        { executable },
      );
      expect(out.semanticExecution?.status).toBe('error');
      expect(out.observations).toEqual(b.observations);
    },
    20000,
  );
  it('refuses unapproved redacted origin before reserving or generating', async () => {
    const t = input(),
      b = await base(t),
      reserve = vi.fn(),
      generate = vi.fn<SemanticGenerate>();
    const out = await addSemanticObservations(
      t,
      b,
      { ...config, origin: 'reviewed_redacted' },
      generate,
      reserve,
      { executable },
    );
    expect(out.semanticExecution?.errorCode).toBe('semantic_privacy_review_required');
    expect(reserve).not.toHaveBeenCalled();
    expect(generate).not.toHaveBeenCalled();
  }, 20000);
  it('includes model/config and prompt in versioned task identity, keeping disabled identity unchanged', () => {
    expect(withSemanticRevision('base', DISABLED_SEMANTIC_CONFIG)).toBe('base');
    expect(withSemanticRevision('base', config)).not.toBe(
      withSemanticRevision('base', { ...config, model: 'different' }),
    );
    expect(semanticConfigDigest(config)).toBe(semanticConfigDigest({ ...config }));
  });
  it('uses injected existing generateObject with actual bounded options, no SDK/network', async () => {
    const t = input();
    const generateObject = vi.fn().mockResolvedValue(proposal(t));
    const initialize = vi.fn().mockResolvedValue({ generateObject });
    const controller = new AbortController();
    const result = await createSemanticGenerator(initialize)(t, config, controller.signal);
    expect(validateSemanticCandidate(result.candidate, t)).toEqual(proposal(t));
    expect(generateObject.mock.calls[0][1]).toMatchObject({
      maxOutputTokens: config.maxTokens,
      disableRetries: true,
      signal: controller.signal,
    });
    expect(generateObject.mock.calls[0][0].messages[1].content).not.toContain('"score"');
    expect(initialize).toHaveBeenCalledTimes(1);
  });
});
