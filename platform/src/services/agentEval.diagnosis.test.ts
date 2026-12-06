import { beforeEach, describe, expect, it, vi } from 'vitest';

import { lambdaClient } from '@/libs/trpc/client';

import { agentEvalService } from './agentEval';

vi.mock('@/libs/trpc/client', () => ({
  lambdaClient: {
    agentEval: { startRun: { mutate: vi.fn() }, createRun: { mutate: vi.fn() } },
    agentEvalExternal: {
      diagnosisRequest: { mutate: vi.fn() },
      diagnosisProcess: { mutate: vi.fn() },
      diagnosisList: { query: vi.fn() },
      diagnosisGet: { query: vi.fn() },
      diagnosisTrace: { query: vi.fn() },
      diagnosisReport: { query: vi.fn() },
    },
  },
}));

beforeEach(() => vi.clearAllMocks());

describe('diagnostic client methods use the existing owner-scoped API', () => {
  it('creates diagnostics for a run without starting an Agent or processing automatically', async () => {
    await agentEvalService.requestDiagnosis('run');
    expect(lambdaClient.agentEvalExternal.diagnosisRequest.mutate).toHaveBeenCalledWith({
      runId: 'run',
    });
    expect(lambdaClient.agentEvalExternal.diagnosisProcess.mutate).not.toHaveBeenCalled();
    expect(lambdaClient.agentEval.startRun.mutate).not.toHaveBeenCalled();
    expect(lambdaClient.agentEval.createRun.mutate).not.toHaveBeenCalled();
  });
  it('lists only the requested run', async () => {
    await agentEvalService.listDiagnoses('run');
    expect(lambdaClient.agentEvalExternal.diagnosisList.query).toHaveBeenCalledWith({
      runId: 'run',
    });
  });
  it('reads one diagnostic', async () => {
    await agentEvalService.getDiagnosis('job');
    expect(lambdaClient.agentEvalExternal.diagnosisGet.query).toHaveBeenCalledWith({ id: 'job' });
  });
  it('reads the original trace for the selected job', async () => {
    await agentEvalService.getDiagnosisTrace('job');
    expect(lambdaClient.agentEvalExternal.diagnosisTrace.query).toHaveBeenCalledWith({ id: 'job' });
  });
  it('does not invent an environment for the report', async () => {
    await agentEvalService.getDiagnosisReport('run');
    expect(lambdaClient.agentEvalExternal.diagnosisReport.query).toHaveBeenCalledWith({
      runId: 'run',
    });
  });
  it('processing is an explicit, single-job mutation', async () => {
    await agentEvalService.processDiagnosis('job');
    expect(lambdaClient.agentEvalExternal.diagnosisProcess.mutate).toHaveBeenCalledWith({
      id: 'job',
    });
  });
  it('preserves API failures instead of returning a fabricated report', async () => {
    vi.mocked(lambdaClient.agentEvalExternal.diagnosisReport.query).mockRejectedValueOnce(
      new Error('denied'),
    );
    await expect(agentEvalService.getDiagnosisReport('run')).rejects.toThrow('denied');
  });
});
