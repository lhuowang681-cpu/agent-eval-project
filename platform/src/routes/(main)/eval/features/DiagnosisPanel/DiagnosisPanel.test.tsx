import '@testing-library/jest-dom/vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import type { PropsWithChildren } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import words from '@/locales/default/eval';
import { agentEvalService } from '@/services/agentEval';

import DiagnosisPanel from './index';

vi.mock('@/services/agentEval', () => ({
  agentEvalService: {
    listDiagnoses: vi.fn(),
    requestDiagnosis: vi.fn(),
    processDiagnosis: vi.fn(),
    getDiagnosis: vi.fn(),
    getDiagnosisTrace: vi.fn(),
    getDiagnosisReport: vi.fn(),
  },
}));
vi.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (key: string) => (words as Record<string, string>)[key] ?? key }),
}));
// Only external visual primitives are replaced; all real panel state, effects,
// user handlers and evidence rendering execute against an entirely local service.
vi.mock('antd', async (importOriginal) => ({
  ...(await importOriginal<typeof import('antd')>()),
  Card: ({ children, title }: PropsWithChildren<{ title: string }>) => (
    <section>
      <h2>{title}</h2>
      {children}
    </section>
  ),
  Tag: ({ children }: PropsWithChildren) => <span>{children}</span>,
  Button: ({
    children,
    onClick,
    disabled,
  }: PropsWithChildren<{ onClick: () => void; disabled?: boolean }>) => (
    <button disabled={disabled} onClick={onClick}>
      {children}
    </button>
  ),
  Alert: ({ message }: { message: string }) => <div role="alert">{message}</div>,
  Drawer: ({
    children,
    open,
    title,
    onClose,
  }: PropsWithChildren<{ open: boolean; title: string; onClose: () => void }>) =>
    open ? (
      <aside aria-label={title}>
        {children}
        <button onClick={onClose}>close</button>
      </aside>
    ) : null,
}));

const job = (
  id = 'job1',
  status = 'pending',
  caseId = 'case1',
  threadId: string | null = null,
) => ({
  id,
  status,
  scope: { runId: 'run1', caseId, threadId },
  result: undefined,
});
const node = {
  id: 'node1',
  sourcePointer: 'messages.1.content',
  content: '<img src=x onerror=alert(1)>',
  role: 'tool',
};
const accepted = () => ({
  ...job('job1', 'success'),
  result: {
    observations: [
      {
        summary: 'Observed local execution failure',
        evidenceRefs: [{ nodeId: 'node1', field: 'content', quote: node.content }],
      },
    ],
    audit: {
      reviewVersion: 2,
      reviews: [
        {
          decision: 'supported',
          existence: 'valid',
          source: 'known_with_partial_trace',
          localSupport: 'supported',
          causalSupport: 'insufficient',
          global: { complete: false },
          issues: [],
          candidate: { summary: 'candidate' },
        },
        {
          decision: 'needs_review',
          existence: 'invalid',
          source: 'insufficient',
          localSupport: 'insufficient',
          causalSupport: 'insufficient',
          global: { complete: false },
          issues: ['invalid_reference'],
          candidate: { summary: 'unsupported claim' },
        },
      ],
    },
  },
});
const mockList = (jobs: unknown[]) =>
  vi.mocked(agentEvalService.listDiagnoses).mockResolvedValue(jobs as any);

beforeEach(() => {
  vi.resetAllMocks();
  mockList([]);
  vi.mocked(agentEvalService.requestDiagnosis).mockResolvedValue([]);
  vi.mocked(agentEvalService.getDiagnosisTrace).mockResolvedValue({ nodes: [node] } as any);
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe('diagnosis panel actual behavior without network or inference', () => {
  it('does not enqueue or process on mount and disables writes while run is active', async () => {
    render(<DiagnosisPanel runId="run1" runStatus="running" />);
    await waitFor(() => expect(agentEvalService.listDiagnoses).toHaveBeenCalledWith('run1'));
    expect(screen.getByRole('button', { name: words['diagnosis.request'] })).toBeDisabled();
    expect(agentEvalService.requestDiagnosis).not.toHaveBeenCalled();
    expect(agentEvalService.processDiagnosis).not.toHaveBeenCalled();
    expect(agentEvalService.getDiagnosisReport).not.toHaveBeenCalled();
  });
  it('shows the zero-eligible-case receipt and never starts processing', async () => {
    render(<DiagnosisPanel runId="run1" runStatus="completed" />);
    fireEvent.click(screen.getByRole('button', { name: words['diagnosis.request'] }));
    await screen.findByText(words['diagnosis.noEligibleCases']);
    expect(agentEvalService.requestDiagnosis).toHaveBeenCalledTimes(1);
    expect(agentEvalService.processDiagnosis).not.toHaveBeenCalled();
  });
  it('polls pending state without processing or building reports', async () => {
    vi.useFakeTimers();
    mockList([job()]);
    render(<DiagnosisPanel runId="run1" runStatus="completed" />);
    await act(async () => {});
    expect(agentEvalService.listDiagnoses).toHaveBeenCalledTimes(1);
    mockList([job('job1', 'error')]);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3000);
    });
    expect(agentEvalService.listDiagnoses).toHaveBeenCalledTimes(2);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(6000);
    });
    expect(agentEvalService.listDiagnoses).toHaveBeenCalledTimes(2);
    expect(agentEvalService.processDiagnosis).not.toHaveBeenCalled();
    expect(agentEvalService.getDiagnosisReport).not.toHaveBeenCalled();
  });
  it('processes at most five jobs only after the user clicks', async () => {
    mockList(Array.from({ length: 7 }, (_, i) => job('job' + i)));
    render(<DiagnosisPanel runId="run1" runStatus="completed" />);
    const button = screen.getByRole('button', { name: words['diagnosis.processBatch'] });
    await waitFor(() => expect(button).not.toBeDisabled());
    expect(agentEvalService.processDiagnosis).not.toHaveBeenCalled();
    fireEvent.click(button);
    await waitFor(() => expect(agentEvalService.processDiagnosis).toHaveBeenCalledTimes(5));
    expect(vi.mocked(agentEvalService.processDiagnosis).mock.calls.map((x) => x[0])).toEqual([
      'job0',
      'job1',
      'job2',
      'job3',
      'job4',
    ]);
  });
  it('shows accepted and rejected evidence, fetching only the selected job and escaping original text', async () => {
    const current = accepted();
    mockList([current]);
    vi.mocked(agentEvalService.getDiagnosis).mockResolvedValue(current as any);
    const { container } = render(<DiagnosisPanel runId="run1" runStatus="completed" />);
    fireEvent.click(await screen.findByRole('button', { name: words['diagnosis.details'] }));
    await screen.findByText('Observed local execution failure');
    expect(agentEvalService.getDiagnosis).toHaveBeenCalledWith('job1');
    expect(agentEvalService.getDiagnosisTrace).toHaveBeenCalledWith('job1');
    expect(screen.getByText('invalid_reference')).toBeInTheDocument();
    expect(screen.getByText(node.content)).toBeInTheDocument();
    expect(container.querySelector('img')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'node1 · content' }));
    expect(screen.getByText(node.sourcePointer)).toBeInTheDocument();
    expect(screen.getAllByText(words['diagnosis.partial'])).toHaveLength(2);
  });
  it('labels old rule observations as unconfirmed instead of supported facts', async () => {
    const old = { ...accepted(), result: { observations: accepted().result.observations } };
    mockList([old]);
    vi.mocked(agentEvalService.getDiagnosis).mockResolvedValue(old as any);
    render(<DiagnosisPanel runId="run1" runStatus="completed" />);
    fireEvent.click(await screen.findByRole('button', { name: words['diagnosis.details'] }));
    await screen.findByText(words['diagnosis.legacyHint']);
    expect(screen.queryByText(words['diagnosis.accepted'])).toBeNull();
  });
  it('filters Case details by both case and selected k-thread, without a Run-wide request button', async () => {
    mockList([
      job('first', 'pending', 'case1', 'thread1'),
      job('second', 'pending', 'case1', 'thread2'),
      job('other', 'pending', 'case2', 'thread1'),
    ]);
    render(<DiagnosisPanel caseId="case1" runId="run1" runStatus="completed" threadId="thread2" />);
    await screen.findByText('thread2');
    expect(screen.queryByText('thread1')).toBeNull();
    expect(screen.queryByRole('button', { name: words['diagnosis.request'] })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: words['diagnosis.processOne'] }));
    await waitFor(() => expect(agentEvalService.processDiagnosis).toHaveBeenCalledWith('second'));
    expect(agentEvalService.processDiagnosis).toHaveBeenCalledTimes(1);
  });
  it('shows a legacy skip and neutral empty report rather than claiming no faults', async () => {
    vi.mocked(agentEvalService.getDiagnosisReport).mockResolvedValue({
      summary: { uniqueEvents: 0, patterns: 0, executionTasks: 0, distinctBusinessCaseIds: 0 },
      groups: [],
      skipped: [{ code: 'legacy_unreviewed' }],
      errors: [],
      jobCounts: { pending: 0, processing: 0 },
    } as any);
    render(<DiagnosisPanel runId="run1" runStatus="completed" />);
    fireEvent.click(screen.getByRole('button', { name: words['diagnosis.runReport'] }));
    await screen.findByText(words['diagnosis.legacyHint']);
    expect(screen.getByText(words['diagnosis.noConfirmedEvents'])).toBeInTheDocument();
    expect(agentEvalService.getDiagnosisReport).toHaveBeenCalledWith('run1');
  });
  it('shows unknown severity and recovery and warns about incomplete jobs', async () => {
    vi.mocked(agentEvalService.getDiagnosisReport).mockResolvedValue({
      summary: { uniqueEvents: 1, patterns: 1, executionTasks: 1, distinctBusinessCaseIds: 1 },
      groups: [
        {
          pattern: { tool: 'orders.lookup' },
          uniqueEvents: 1,
          severityKnown: false,
          maxSeverity: 1,
          unknownRecoveryEvents: 1,
        },
      ],
      skipped: [],
      errors: [],
      jobCounts: { pending: 1, processing: 0 },
    } as any);
    render(<DiagnosisPanel runId="run1" runStatus="completed" />);
    fireEvent.click(screen.getByRole('button', { name: words['diagnosis.runReport'] }));
    await screen.findByText('orders.lookup');
    expect(screen.getByText(words['diagnosis.reportIncomplete'])).toBeInTheDocument();
    expect(screen.getByText(new RegExp(words['diagnosis.unrated']))).toBeInTheDocument();
    expect(screen.getByText(new RegExp(words['diagnosis.unknownRecovery']))).toBeInTheDocument();
  });
  it('surfaces RPC failures without substituting a fake success', async () => {
    vi.mocked(agentEvalService.requestDiagnosis).mockRejectedValueOnce(new Error('denied'));
    render(<DiagnosisPanel runId="run1" runStatus="completed" />);
    fireEvent.click(screen.getByRole('button', { name: words['diagnosis.request'] }));
    await screen.findByText(words['diagnosis.error']);
    expect(agentEvalService.processDiagnosis).not.toHaveBeenCalled();
  });
  it('opens the exact representative job by trajectory, digest and execution scope', async () => {
    const identity = { trajectoryId: 'exact-trajectory', inputDigest: 'exact-digest' };
    const target = { ...job('target', 'success', 'case2', 'thread2'), ...identity };
    const wrongCase = { ...job('wrong-case', 'success', 'case1', 'thread2'), ...identity };
    const wrongThread = { ...job('wrong-thread', 'success', 'case2', 'thread1'), ...identity };
    const wrongDigest = { ...target, id: 'wrong-digest', inputDigest: 'other-digest' };
    mockList([wrongCase, wrongThread, wrongDigest, target]);
    vi.mocked(agentEvalService.getDiagnosis).mockResolvedValue(target as any);
    vi.mocked(agentEvalService.getDiagnosisReport).mockResolvedValue({
      summary: { uniqueEvents: 1, patterns: 1 },
      groups: [
        {
          pattern: { tool: 'orders.lookup' },
          typicalTrace: 'duplicate-external-trace',
          representatives: {
            typical: { ...identity, runId: 'run1', caseId: 'case2', threadId: 'thread2' },
            debug: {
              ...identity,
              trajectoryId: 'missing-job',
              runId: 'run1',
              caseId: 'case2',
              threadId: 'thread2',
            },
          },
        },
      ],
      auditIndex: [wrongCase, wrongThread, wrongDigest, target].map((item) => ({
        trajectoryId: item.trajectoryId,
        jobId: item.id,
      })),
      skipped: [],
      errors: [],
      jobCounts: { pending: 0, processing: 0 },
    } as any);
    render(<DiagnosisPanel runId="run1" runStatus="completed" />);
    await waitFor(() => expect(agentEvalService.listDiagnoses).toHaveBeenCalled());
    fireEvent.click(screen.getByRole('button', { name: words['diagnosis.runReport'] }));
    fireEvent.click(await screen.findByRole('button', { name: 'exact-trajectory' }));
    await waitFor(() => expect(agentEvalService.getDiagnosis).toHaveBeenCalledWith('target'));
    expect(agentEvalService.getDiagnosisTrace).toHaveBeenCalledWith('target');
    expect(agentEvalService.getDiagnosis).toHaveBeenCalledTimes(1);
    expect(
      screen.getByText(`${words['diagnosis.representative.debug']}: missing-job`),
    ).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'missing-job' })).not.toBeInTheDocument();
    expect(
      screen.queryByRole('button', { name: 'duplicate-external-trace' }),
    ).not.toBeInTheDocument();
  });
  it('shows semantic comparison types and recorded model status without starting inference', async () => {
    const current = accepted() as any;
    current.result.observations[0].category = 'parameter_task_mismatch';
    current.result.observations[0].comparison = { key: 'year', expected: 2025, actual: '2024' };
    current.result.semanticExecution = {
      status: 'completed',
      provider: 'offline-fixture',
      model: 'fixture-model',
      attempts: 1,
    };
    mockList([current]);
    vi.mocked(agentEvalService.getDiagnosis).mockResolvedValue(current);
    render(<DiagnosisPanel runId="run1" runStatus="completed" />);
    fireEvent.click(await screen.findByRole('button', { name: words['diagnosis.details'] }));
    await screen.findByText(words['diagnosis.semantic.completed']);
    expect(screen.getByText('year')).toBeInTheDocument();
    expect(screen.getByText('2025')).toBeInTheDocument();
    expect(screen.getByText('"2024"')).toBeInTheDocument();
    expect(screen.getAllByText(words['diagnosis.reviewMeaning'])).toHaveLength(2);
    expect(agentEvalService.processDiagnosis).not.toHaveBeenCalled();
    expect(agentEvalService.requestDiagnosis).not.toHaveBeenCalled();
  });
  it('labels an unrecognized or missing task status as unknown', async () => {
    mockList([{ ...job(), status: null }]);
    render(<DiagnosisPanel runId="run1" runStatus="completed" />);
    await screen.findByText(words['diagnosis.value.unknown']);
    expect(screen.getByRole('button', { name: words['diagnosis.processBatch'] })).toBeDisabled();
    expect(agentEvalService.processDiagnosis).not.toHaveBeenCalled();
  });
  it('does not submit repeated requests while the first request is pending', async () => {
    let finish: (value: any) => void = () => {};
    vi.mocked(agentEvalService.requestDiagnosis).mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          finish = resolve;
        }),
    );
    render(<DiagnosisPanel runId="run1" runStatus="completed" />);
    const button = screen.getByRole('button', { name: words['diagnosis.request'] });
    fireEvent.click(button);
    fireEvent.click(button);
    expect(agentEvalService.requestDiagnosis).toHaveBeenCalledTimes(1);
    await act(async () => {
      finish([{ created: false }]);
    });
    expect(screen.getByText(words['diagnosis.requested'])).toBeInTheDocument();
    expect(agentEvalService.processDiagnosis).not.toHaveBeenCalled();
  });
  it('ignores a late detail response after changing the Case/thread scope', async () => {
    const current = accepted();
    mockList([current]);
    let resolve: (value: any) => void = () => {};
    vi.mocked(agentEvalService.getDiagnosis).mockImplementationOnce(
      () =>
        new Promise((r) => {
          resolve = r;
        }),
    );
    const { rerender } = render(
      <DiagnosisPanel caseId="case1" runId="run1" runStatus="completed" threadId={null} />,
    );
    fireEvent.click(await screen.findByRole('button', { name: words['diagnosis.details'] }));
    rerender(
      <DiagnosisPanel caseId="case2" runId="run1" runStatus="completed" threadId="thread2" />,
    );
    await act(async () => {
      resolve(current);
    });
    expect(screen.queryByText('Observed local execution failure')).toBeNull();
  });
});
