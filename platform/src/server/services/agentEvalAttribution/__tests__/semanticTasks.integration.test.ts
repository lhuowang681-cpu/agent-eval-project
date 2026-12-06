// @vitest-environment node
import { eq } from 'drizzle-orm';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { AgentEvalRunModel, AgentEvalRunTopicModel } from '@/database/models/agentEval';
import { asyncTasks, messagePlugins, messages } from '@/database/schemas';
import {
  cleanupDB,
  serverDB,
  setupEvalChain,
  setupMultiCaseRun,
  userId,
} from '@/server/services/agentEvalRun/__tests__/_setup';

import { AgentEvalAttributionService } from '..';
import type { Diagnostic, Trajectory } from '../contracts';
import { DISABLED_SEMANTIC_CONFIG } from '../semantic';
import type { SemanticConfig, SemanticGenerate } from '../semantic';
import { diagnosticFixture } from './fixtures';

const executable = process.env.EVAL_ATTRIBUTION_PYTHON ?? 'python';
const config: SemanticConfig = {
  ...DISABLED_SEMANTIC_CONFIG,
  enabled: true,
  provider: 'openai',
  model: 'memory-fixture',
  maxRequestsPerJob: 1,
};
beforeEach(async () => {
  await serverDB.delete(asyncTasks);
  await cleanupDB();
  vi.stubEnv('EVAL_ATTRIBUTION_REVIEW_ENGINE', 'five_dimensions');
});
afterEach(() => {
  vi.unstubAllEnvs();
});
async function failedCase() {
  const chain = await setupEvalChain({
    assistantOutput: 'Wrong answer',
    totalCases: 1,
    datasetEvalMode: 'contains',
  });
  await new AgentEvalRunModel(serverDB, userId).update(chain.run.id, { status: 'completed' });
  await new AgentEvalRunTopicModel(serverDB, userId).updateByRunAndTopic(
    chain.run.id,
    chain.topic.id,
    { status: 'failed', score: 0, passed: false },
  );
  return { chain, request: { runId: chain.run.id, caseId: chain.testCase.id } };
}
function emptyReviewed(input: Trajectory): Diagnostic {
  return {
    ...diagnosticFixture(input),
    audit: { reviewVersion: 2, engine: 'five_dimensions', reviews: [] },
  };
}
const abstain: SemanticGenerate = async (input) => ({
  candidate: {
    schemaVersion: 1,
    scope: input.scope,
    inputDigest: input.inputDigest,
    decision: 'abstain',
    observations: [],
  },
});

describe('semantic job configuration and exactly-once reservation (in-memory generator)', () => {
  it('stores a configuration snapshot and deduplicates provider attempts under duplicate processing', async () => {
    const { request } = await failedCase();
    const generate = vi.fn(abstain);
    const service = new AgentEvalAttributionService(serverDB, userId, {
      runner: async (input) => emptyReviewed(input),
      engineRevision: 'stable-fixture',
      semantic: config,
      semanticGenerate: generate,
      executable,
    });
    const [a, b] = await Promise.all([service.enqueue(request), service.enqueue(request)]);
    expect(a.id).toBe(b.id);
    await Promise.all([service.processJob(a.id), service.processJob(a.id)]);
    expect(generate).toHaveBeenCalledTimes(1);
    expect((await service.getJob(a.id))?.result?.semanticExecution?.status).toBe('completed');
    const [row] = await serverDB.select().from(asyncTasks).where(eq(asyncTasks.id, a.id));
    expect(row.metadata).toMatchObject({ semanticConfig: config, semanticRequestReserved: true });
    expect((await service.processJob(a.id)).claimed).toBe(false);
    expect(generate).toHaveBeenCalledTimes(1);
  }, 30000);
  it('does not retry a generation already reserved by an abandoned worker', async () => {
    const { request } = await failedCase();
    const generate = vi.fn(abstain);
    const service = new AgentEvalAttributionService(serverDB, userId, {
      runner: async (input) => emptyReviewed(input),
      engineRevision: 'stable-fixture',
      semantic: config,
      semanticGenerate: generate,
      executable,
    });
    const receipt = await service.enqueue(request);
    const [row] = await serverDB.select().from(asyncTasks).where(eq(asyncTasks.id, receipt.id));
    await serverDB
      .update(asyncTasks)
      .set({
        status: 'processing',
        updatedAt: new Date('2000-01-01T00:00:00Z'),
        metadata: { ...(row.metadata as Record<string, unknown>), semanticRequestReserved: true },
      })
      .where(eq(asyncTasks.id, receipt.id));
    await service.processPending();
    expect(generate).not.toHaveBeenCalled();
    expect(await service.getJob(receipt.id)).toMatchObject({
      status: 'success',
      result: { semanticExecution: { status: 'budget_exhausted' } },
    });
  }, 30000);
  it('does not reclaim a live lease during the additional semantic deadline window', async () => {
    const { request } = await failedCase();
    let clock = new Date('2030-01-01T00:00:00Z');
    let release: ((out: Diagnostic) => void) | undefined;
    let capture: Trajectory | undefined;
    let started: (() => void) | undefined;
    const start = new Promise<void>((resolve) => {
      started = resolve;
    });
    const runner = vi.fn(async (input: Trajectory) => {
      capture = input;
      started!();
      return new Promise<Diagnostic>((resolve) => {
        release = resolve;
      });
    });
    const service = new AgentEvalAttributionService(serverDB, userId, {
      runner,
      now: () => clock,
      engineRevision: 'lease-fixture',
      semantic: config,
      semanticGenerate: abstain,
      executable,
    });
    const receipt = await service.enqueue(request);
    const work = service.processJob(receipt.id);
    await start;
    clock = new Date(clock.getTime() + 22000);
    expect((await service.processJob(receipt.id)).claimed).toBe(false);
    expect(runner).toHaveBeenCalledTimes(1);
    release!(emptyReviewed(capture!));
    await work;
  }, 30000);
  it('separates changed model configurations and refuses mismatched queued work', async () => {
    const { request } = await failedCase();
    const generate = vi.fn(abstain);
    const options = {
      runner: async (input: Trajectory) => emptyReviewed(input),
      engineRevision: 'config-fixture',
      semanticGenerate: generate,
      executable,
    };
    const a = new AgentEvalAttributionService(serverDB, userId, { ...options, semantic: config });
    const b = new AgentEvalAttributionService(serverDB, userId, {
      ...options,
      semantic: { ...config, model: 'different-fixture' },
    });
    const first = await a.enqueue(request),
      second = await b.enqueue(request);
    expect(first.id).not.toBe(second.id);
    await b.processJob(first.id);
    expect(await a.getJob(first.id)).toMatchObject({
      status: 'error',
      error: { code: 'engine_changed' },
    });
    expect(generate).not.toHaveBeenCalled();
  }, 30000);
  it('refuses enabled semantic configuration with a legacy baseline before any worker call', () => {
    vi.stubEnv('EVAL_ATTRIBUTION_REVIEW_ENGINE', 'legacy');
    expect(
      () =>
        new AgentEvalAttributionService(serverDB, userId, {
          semantic: config,
          semanticGenerate: abstain,
        }),
    ).toThrow(expect.objectContaining({ code: 'semantic_requires_five_dimensions' }));
  });
});

describe('default report environment is a logical run scope', () => {
  it('groups matching failures from two cases in one run without pretending to infer deployment metadata', async () => {
    const setup = await setupMultiCaseRun(
      [{ assistantOutput: 'Wrong A' }, { assistantOutput: 'Wrong B' }],
      { datasetEvalMode: 'contains' },
    );
    await new AgentEvalRunModel(serverDB, userId).update(setup.run.id, { status: 'completed' });
    for (const c of setup.cases) {
      await new AgentEvalRunTopicModel(serverDB, userId).updateByRunAndTopic(
        setup.run.id,
        c.topic.id,
        { status: 'failed', score: 0, passed: false },
      );
      const callId = 'call-' + c.testCase.id;
      const [call] = await serverDB
        .insert(messages)
        .values({
          userId,
          topicId: c.topic.id,
          role: 'assistant',
          content: 'Calling',
          tools: [
            {
              id: callId,
              type: 'mcp',
              identifier: 'orders',
              apiName: 'lookup',
              arguments: '{"id":1}',
            },
          ],
          createdAt: new Date('2030-01-01T00:00:00Z'),
        })
        .returning();
      const [result] = await serverDB
        .insert(messages)
        .values({
          userId,
          topicId: c.topic.id,
          parentId: call.id,
          role: 'tool',
          content: '{"success":false,"message":"service unavailable"}',
          createdAt: new Date('2030-01-01T00:00:01Z'),
        })
        .returning();
      await serverDB
        .insert(messagePlugins)
        .values({
          id: result.id,
          userId,
          identifier: 'orders',
          apiName: 'lookup',
          toolCallId: callId,
          arguments: '{"id":1}',
        });
    }
    const service = new AgentEvalAttributionService(serverDB, userId, { executable });
    const jobs = await service.enqueueRun(setup.run.id);
    expect(jobs).toHaveLength(2);
    for (const j of jobs) await service.processJob(j.id);
    const report = await service.reportForRun(setup.run.id);
    expect(report.summary.uniqueEvents).toBe(2);
    expect(report.summary.patterns).toBe(1);
    expect(report.groups[0].pattern).toMatchObject({ environment: 'run:' + setup.run.id });
    expect(report.groups[0].rootCause).toBeNull();
    expect(report.groups[0].moduleId).toBeNull();
  }, 30000);
});
