import { afterEach, describe, expect, it, vi } from 'vitest';

import { AttributionError, diagnosticSchema, digest, validateDiagnostic } from '../contracts';
import type { Diagnostic, Trajectory } from '../contracts';
import { getEngineRevision, runPython } from '../python';
import { diagnosticFixture, trajectoryFixture } from './fixtures';

const executable = process.env.EVAL_ATTRIBUTION_PYTHON ?? 'python';

afterEach(() => {
  vi.unstubAllEnvs();
});

function partialTrajectory(): Trajectory {
  const input = trajectoryFixture();
  input.coverage = {
    source: 'database_messages',
    complete: false,
    warnings: ['provider_request_payload_unavailable'],
  };
  input.inputDigest = digest({ ...input, inputDigest: undefined });
  return input;
}

function auditOf(output: Diagnostic): NonNullable<Diagnostic['audit']> {
  expect(output.audit).toBeDefined();
  if (!output.audit) throw new Error('Expected a real five-dimensional Python response');
  return output.audit;
}

async function reviewedFixture() {
  vi.stubEnv('EVAL_ATTRIBUTION_REVIEW_ENGINE', 'five_dimensions');
  const input = partialTrajectory();
  const output = await runPython(input, { executable });
  return { input, output };
}

function expectContractError(output: Diagnostic, input: Trajectory, code: string) {
  let caught: unknown;
  try {
    validateDiagnostic(output, input);
  } catch (error) {
    caught = error;
  }
  expect(caught).toBeInstanceOf(AttributionError);
  expect(caught).toMatchObject({ code });
}

describe('real Python five-dimensional contract integration', () => {
  it('retains a local fact from partial coverage without changing score or identity', async () => {
    const input = partialTrajectory();
    const before = structuredClone(input);
    vi.stubEnv('EVAL_ATTRIBUTION_REVIEW_ENGINE', 'five_dimensions');
    const output = await runPython(input, { executable });

    expect(output.jobExecution.status).toBe('completed');
    expect(output.schemaVersion).toBe(1);
    expect(output.observations).toHaveLength(1);
    expect(output.observations[0]).toMatchObject({
      category: 'observed_execution_failure',
      claimLevel: 'observation',
      moduleId: null,
      nodeId: input.nodes[2].id,
    });
    const audit = auditOf(output);
    expect(audit.reviewVersion).toBe(2);
    expect(audit.engine).toBe('five_dimensions');
    expect(audit.reviews[0]).toMatchObject({
      existence: 'valid',
      source: 'known_with_partial_trace',
      localSupport: 'supported',
      causalSupport: 'insufficient',
      global: before.coverage,
      decision: 'supported',
    });
    expect(output.review?.support.status).toBe('supported');
    expect(output.diagnosis.moduleId).toBeNull();
    expect(output.diagnosis.status).toBe('needs_review');
    expect(validateDiagnostic(output, input)).toEqual(output);
    expect(input).toEqual(before);
  }, 20000);

  it('rejects retained observations inside a review marked rejected', async () => {
    const { input, output } = await reviewedFixture();
    const changed = structuredClone(output);
    auditOf(changed).reviews[0].decision = 'needs_review';
    expectContractError(changed, input, 'rejected_observation_leak');
  }, 20000);

  it('rejects a confirmed observation with no supporting audit review', async () => {
    const { input, output } = await reviewedFixture();
    const changed = structuredClone(output);
    auditOf(changed).reviews = [];
    expectContractError(changed, input, 'unaudited_observation');
  }, 20000);

  it.each(['root', 'module'] as const)(
    'rejects unproven %s responsibility in the returned diagnosis',
    async (claim) => {
      const { input, output } = await reviewedFixture();
      const changed = structuredClone(output);
      if (claim === 'root') changed.diagnosis.claimLevel = 'root_cause';
      else changed.diagnosis.moduleId = 'L2.2';
      expectContractError(changed, input, 'unsupported_conclusion');
    },
    20000,
  );

  it('rejects an audit that silently upgrades global coverage', async () => {
    const { input, output } = await reviewedFixture();
    const changed = structuredClone(output);
    auditOf(changed).reviews[0].global.complete = true;
    expectContractError(changed, input, 'coverage_mismatch');
  }, 20000);

  it('continues parsing and validating persisted legacy diagnostics without an audit field', () => {
    const input = partialTrajectory();
    const legacy = diagnosticFixture(input);
    expect(legacy.audit).toBeUndefined();
    expect(diagnosticSchema.parse(legacy)).toEqual(legacy);
    expect(validateDiagnostic(legacy, input)).toEqual(legacy);
    expect(input.evaluation.status).toBe('failed');
  });

  it('uses five-dimensional review in the unconfigured maintained runtime', async () => {
    vi.stubEnv('EVAL_ATTRIBUTION_REVIEW_ENGINE', undefined);
    const input = partialTrajectory();
    const output = await runPython(input, { executable });
    expect(output.jobExecution.status).toBe('completed');
    expect(output.observations[0].category).toBe('observed_execution_failure');
    expect(output.audit?.engine).toBe('five_dimensions');
    expect(output.review?.support.status).toBe('supported');
    expect(validateDiagnostic(output, input)).toEqual(output);
  }, 20000);

  it('runs explicit legacy rollback with the same real Python input', async () => {
    const input = partialTrajectory();
    const before = structuredClone(input);
    vi.stubEnv('EVAL_ATTRIBUTION_REVIEW_ENGINE', 'legacy');
    const legacy = await runPython(input, { executable });
    vi.stubEnv('EVAL_ATTRIBUTION_REVIEW_ENGINE', 'five_dimensions');
    const selected = await runPython(input, { executable });
    expect(legacy.audit).toBeUndefined();
    expect(legacy.review?.support.status).toBe('insufficient');
    expect(auditOf(selected).engine).toBe('five_dimensions');
    expect(selected.review?.support.status).toBe('supported');
    expect(legacy.inputDigest).toBe(selected.inputDigest);
    expect(input).toEqual(before);
  }, 20000);

  it('separates engine revisions so the legacy task cache cannot supply five-dimensional results', async () => {
    vi.stubEnv('EVAL_ATTRIBUTION_REVIEW_ENGINE', 'legacy');
    const legacy = await getEngineRevision();
    vi.stubEnv('EVAL_ATTRIBUTION_REVIEW_ENGINE', 'five_dimensions');
    const selected = await getEngineRevision();
    expect(legacy).toMatch(/^[a-f0-9]{64}$/);
    expect(selected).toMatch(/^[a-f0-9]{64}$/);
    expect(selected).not.toBe(legacy);
    expect(await getEngineRevision()).toBe(selected);
    vi.stubEnv('EVAL_ATTRIBUTION_REVIEW_ENGINE', 'legacy');
    expect(await getEngineRevision()).toBe(legacy);
  });
});
