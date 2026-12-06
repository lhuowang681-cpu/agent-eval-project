import { beforeEach, describe, expect, it, vi } from 'vitest';
import {
  AgentEvalRunModel,
  AgentEvalRunTopicModel,
  AgentEvalTestCaseModel,
} from '@/database/models/agentEval';
import { ThreadModel } from '@/database/models/thread';
import { agents, messages } from '@/database/schemas';
import { AgentEvalRunService } from '@/server/services/agentEvalRun';
import { cleanupDB, serverDB, setupEvalChain, userId } from './_setup';

const { execAgent } = vi.hoisted(() => ({ execAgent: vi.fn() }));
vi.mock('@/server/services/aiAgent', () => ({
  AiAgentService: vi.fn().mockImplementation(() => ({ execAgent })),
}));
vi.mock('@/server/services/agentRuntime/AgentRuntimeService', () => ({
  AgentRuntimeService: vi.fn().mockImplementation(() => ({ interruptOperation: vi.fn() })),
}));
beforeEach(async () => {
  await cleanupDB();
  execAgent.mockReset();
  execAgent.mockResolvedValue({ operationId: 'local-op' });
});

describe('scoring engineering convergence', () => {
  it('persists absent fewShots as an explicit empty frozen list', async () => {
    const chain = await setupEvalChain({ assistantOutput: null, datasetEvalMode: 'contains' });
    await serverDB
      .insert(agents)
      .values({ id: 'frozen-agent', userId, model: 'gpt-4', provider: 'openai', plugins: [] });
    const service = new AgentEvalRunService(serverDB, userId);
    const created = await service.createRun({
      datasetId: chain.dataset.id,
      targetAgentId: 'frozen-agent',
    });
    const persisted = await new AgentEvalRunModel(serverDB, userId).findById(created.id);
    expect(persisted?.config?.agentSnapshot?.fewShots).toEqual([]);
    expect(JSON.parse(JSON.stringify(persisted?.config?.agentSnapshot)).fewShots).toEqual([]);
  });
  it('classifies absent expected as grader error', async () => {
    const service = new AgentEvalRunService(serverDB, userId);
    const chain = await setupEvalChain({
      assistantOutput: 'wrong',
      expected: '42',
      datasetEvalMode: 'contains',
    });
    await new AgentEvalTestCaseModel(serverDB, userId).update(chain.testCase.id, {
      content: { input: 'Question without reference' },
    });
    await service.recordTrajectoryCompletion({
      runId: chain.run.id,
      testCaseId: chain.testCase.id,
      telemetry: { completionReason: 'done' },
    });
    const result = await new AgentEvalRunTopicModel(serverDB, userId).findByRunAndTestCase(
      chain.run.id,
      chain.testCase.id,
    );
    expect(result?.status).toBe('error');
    expect(result?.evalResult?.errorCode).toBe('evaluation_config');
    expect(result?.passed).toBe(false);
  });

  it('keeps a legitimate wrong answer as failed with zero score', async () => {
    const service = new AgentEvalRunService(serverDB, userId);
    const wrong = await setupEvalChain({
      assistantOutput: 'wrong',
      expected: '42',
      datasetEvalMode: 'contains',
    });
    await service.recordTrajectoryCompletion({
      runId: wrong.run.id,
      testCaseId: wrong.testCase.id,
      telemetry: { completionReason: 'done' },
    });
    const failed = await new AgentEvalRunTopicModel(serverDB, userId).findByRunAndTestCase(
      wrong.run.id,
      wrong.testCase.id,
    );
    expect(failed?.status).toBe('failed');
    expect(failed?.score).toBe(0);
    expect(failed?.evalResult?.errorCode).toBeUndefined();
  });

  it('passes the frozen evaluation configuration to single and threaded executions', async () => {
    const chain = await setupEvalChain({ assistantOutput: null, datasetEvalMode: 'contains' });
    const snapshot = {
      model: 'frozen-model',
      provider: 'frozen-provider',
      systemRole: 'Frozen prompt',
      params: { temperature: 0 },
    };
    const service = new AgentEvalRunService(serverDB, userId);
    const run = {
      datasetId: chain.dataset.id,
      targetAgentId: 'owned-agent',
      config: { agentSnapshot: snapshot },
    };
    await service.executeTrajectory({
      run,
      runId: chain.run.id,
      testCase: chain.testCase,
      testCaseId: chain.testCase.id,
    });
    const thread = await new ThreadModel(serverDB, userId).create({
      topicId: chain.topic.id,
      type: 'eval',
    });
    await service.executeThreadTrajectory({
      run,
      runId: chain.run.id,
      testCase: chain.testCase,
      testCaseId: chain.testCase.id,
      topicId: chain.topic.id,
      threadId: thread!.id,
    });
    expect(execAgent).toHaveBeenCalledTimes(2);
    for (const [params] of execAgent.mock.calls)
      expect(params.evalConfigSnapshot).toEqual(snapshot);
  });

  it('keeps best-of-K Case scoring and separately exposes mean per-rubric scores', async () => {
    const chain = await setupEvalChain({
      assistantOutput: null,
      expected: '42',
      datasetEvalMode: 'contains',
    });
    await new AgentEvalRunModel(serverDB, userId).update(chain.run.id, { config: { k: 2 } });
    const threadModel = new ThreadModel(serverDB, userId);
    const first = await threadModel.create({ topicId: chain.topic.id, type: 'eval' });
    const second = await threadModel.create({ topicId: chain.topic.id, type: 'eval' });
    await serverDB.insert(messages).values([
      { content: '42', role: 'assistant', topicId: chain.topic.id, threadId: first!.id, userId },
      {
        content: 'wrong',
        role: 'assistant',
        topicId: chain.topic.id,
        threadId: second!.id,
        userId,
      },
    ]);
    const service = new AgentEvalRunService(serverDB, userId);
    for (const thread of [first!, second!])
      await service.recordThreadCompletion({
        runId: chain.run.id,
        testCaseId: chain.testCase.id,
        topicId: chain.topic.id,
        threadId: thread.id,
        status: 'done',
        telemetry: { completionReason: 'done' },
      });
    const topics = await new AgentEvalRunTopicModel(serverDB, userId).findByRunId(chain.run.id);
    expect(topics[0].score).toBe(1);
    expect(topics[0].passed).toBe(true);
    expect(topics[0].evalResult?.passAllK).toBe(false);
    expect(topics[0].evalResult?.rubricScores).toEqual([
      { rubricId: 'eval-mode-contains', score: 0.5 },
    ]);
    const metrics = await service.evaluateAndFinalizeRun({
      run: { id: chain.run.id, config: { k: 2 } },
      runTopics: topics,
    });
    expect(metrics.averageScore).toBe(1);
    expect(metrics.rubricScores).toEqual({ 'eval-mode-contains': 0.5 });
    expect(metrics.passAtK).toBe(1);
    expect(metrics.passAllK).toBe(0);
  });
});
