import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AgentEvalRunModel, AgentEvalRunTopicModel } from '@/database/models/agentEval';
import { AgentEvalRunService } from '@/server/services/agentEvalRun';
import { initModelRuntimeFromDB } from '@/server/modules/ModelRuntime';
import { AgentEvalRunOrchestrator } from '@/server/services/agentEvalRun/orchestrator';
import { cleanupDB, serverDB, setupEvalChain, setupMultiCaseRun, userId } from './_setup';

vi.mock('@/database/server', async () => {
  const { getTestDB } = await import('@/database/core/getTestDB');
  return { getServerDB: getTestDB };
});
vi.mock('@/server/services/agentRuntime/AgentRuntimeService', () => ({
  AgentRuntimeService: vi.fn().mockImplementation(() => ({ interruptOperation: vi.fn() })),
}));
vi.mock('@/server/modules/ModelRuntime', () => ({ initModelRuntimeFromDB: vi.fn() }));
vi.mock('@/server/services/aiAgent', () => ({ AiAgentService: vi.fn() }));
vi.mock('@/server/services/agent', () => ({ AgentService: vi.fn() }));
beforeEach(cleanupDB);
afterEach(() => vi.restoreAllMocks());

describe('evaluation orchestration failure boundaries', () => {
  it('waits for an in-flight Judge when another Case fails preparation', async () => {
    let finish!: (value: { score: number; reason: string }) => void;
    const generate = vi.fn(
      () =>
        new Promise((resolve) => {
          finish = resolve;
        }),
    );
    vi.mocked(initModelRuntimeFromDB).mockResolvedValue({ generateObject: generate } as any);
    const chain = await setupMultiCaseRun([{ assistantOutput: '42' }, { assistantOutput: '42' }], {
      benchmarkRubrics: [
        {
          id: 'judge',
          name: 'Judge',
          type: 'llm-rubric',
          weight: 1,
          config: { model: 'synthetic-judge', provider: 'openai', criteria: 'Arithmetic' },
        },
      ],
    });
    const runModel = new AgentEvalRunModel(serverDB, userId);
    await runModel.update(chain.run.id, { status: 'running' });
    const orchestrator = await AgentEvalRunOrchestrator.create(userId);
    const pending = orchestrator.onTrajectoryComplete({
      operationId: 'controlled-pending-judge-operation',
      runId: chain.run.id,
      testCaseId: chain.cases[0].testCase.id,
      userId,
      status: 'completed',
      reason: 'stop',
    });
    await vi.waitFor(() => expect(generate).toHaveBeenCalledTimes(1));
    vi.spyOn(AgentEvalRunService.prototype, 'loadTrajectoryData').mockResolvedValueOnce({
      error: 'Test case not found',
    });
    await orchestrator.executeTestCase({
      runId: chain.run.id,
      testCaseId: chain.cases[1].testCase.id,
      userId,
    });
    const duringJudge = await runModel.findById(chain.run.id);
    // Finish the held promise even if the assertion below fails, avoiding leaked work.
    finish({ score: 1, reason: 'Correct synthetic answer' });
    await pending;
    expect(duringJudge?.status).toBe('running');
    expect(duringJudge?.metrics?.completedCases).toBe(1);
    await vi.waitFor(async () => {
      const final = await runModel.findById(chain.run.id);
      expect(final?.status).toBe('completed');
      expect(final?.metrics).toMatchObject({
        passedCases: 1,
        errorCases: 1,
        averageScore: 1,
        completedCases: 2,
      });
    });
  });
  it('turns a Case preparation error into a durable error rather than success:true', async () => {
    const chain = await setupEvalChain({
      assistantOutput: '42',
      expected: '42',
      datasetEvalMode: 'contains',
      totalCases: 1,
    });
    await new AgentEvalRunModel(serverDB, userId).update(chain.run.id, { status: 'running' });
    vi.spyOn(AgentEvalRunService.prototype, 'loadTrajectoryData').mockResolvedValueOnce({
      error: 'Test case not found',
    });
    const orchestrator = await AgentEvalRunOrchestrator.create(userId);
    const result = await orchestrator.executeTestCase({
      runId: chain.run.id,
      testCaseId: chain.testCase.id,
      userId,
    });
    expect(result).toMatchObject({ success: false, error: 'Test case not found' });
    const topic = await new AgentEvalRunTopicModel(serverDB, userId).findByRunAndTestCase(
      chain.run.id,
      chain.testCase.id,
    );
    expect(topic?.status).toBe('error');
    const run = await new AgentEvalRunModel(serverDB, userId).findById(chain.run.id);
    expect(run?.status).toBe('failed');
    expect(run?.metrics?.errorCases).toBe(1);
  });

  it('does not abort another Case when one preparation throws', async () => {
    const chain = await setupMultiCaseRun(
      [
        { expected: '42', assistantOutput: '42' },
        { expected: '42', assistantOutput: '42' },
      ],
      { datasetEvalMode: 'contains' },
    );
    await new AgentEvalRunModel(serverDB, userId).update(chain.run.id, { status: 'running' });
    const orchestrator = await AgentEvalRunOrchestrator.create(userId);
    const attempts = vi
      .spyOn(orchestrator, 'runAgentTrajectory')
      .mockRejectedValueOnce(new Error('controlled preparation failure'))
      .mockResolvedValueOnce({
        topicId: chain.cases[1].topic.id,
        success: true,
        testCaseId: chain.cases[1].testCase.id,
      });
    const results = await Promise.all(
      chain.cases.map((item) =>
        orchestrator.executeTestCase({ runId: chain.run.id, testCaseId: item.testCase.id, userId }),
      ),
    );
    expect(attempts).toHaveBeenCalledTimes(2);
    expect(results[0]).toMatchObject({ success: false });
    expect(results[1]).toMatchObject({ success: true });
    const first = await new AgentEvalRunTopicModel(serverDB, userId).findByRunAndTestCase(
      chain.run.id,
      chain.cases[0].testCase.id,
    );
    expect(first?.status).toBe('error');
  });

  it('observes detached pagination rejection and finalizes pending Cases as errors', async () => {
    const chain = await setupEvalChain({
      assistantOutput: '42',
      expected: '42',
      datasetEvalMode: 'contains',
    });
    await new AgentEvalRunTopicModel(serverDB, userId).updateByRunAndTopic(
      chain.run.id,
      chain.topic.id,
      { status: 'pending' },
    );
    const orchestrator = await AgentEvalRunOrchestrator.create(userId);
    vi.spyOn(orchestrator, 'paginateTestCases').mockRejectedValueOnce(
      new Error('controlled scheduling failure'),
    );
    await orchestrator.runBenchmark({ runId: chain.run.id, userId });
    await vi.waitFor(
      async () => {
        const run = await new AgentEvalRunModel(serverDB, userId).findById(chain.run.id);
        expect(run?.status).toBe('failed');
        expect(run?.metrics?.errorCases).toBe(1);
      },
      { timeout: 5000 },
    );
  });
});
