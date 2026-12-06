'use client';

import { Alert, Button, Card, Drawer, Tag } from 'antd';
import { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { agentEvalService } from '@/services/agentEval';

type ListedJob = Awaited<ReturnType<typeof agentEvalService.listDiagnoses>>[number];
type Job = NonNullable<ListedJob>;
type Trace = Awaited<ReturnType<typeof agentEvalService.getDiagnosisTrace>>;
type Report = Awaited<ReturnType<typeof agentEvalService.getDiagnosisReport>>;

export interface DiagnosisPanelProps {
  caseId?: string;
  compact?: boolean;
  runId: string;
  runStatus: string;
  threadId?: string | null;
}

const POLLING_MS = 3000;
const MAX_PROCESS_BATCH = 5;
const record = (value: unknown): Record<string, unknown> =>
  value && typeof value === 'object' ? (value as Record<string, unknown>) : {};
const amount = (value: unknown) => (typeof value === 'number' ? value : '—');

/** User-triggered local diagnosis. Polling only reads job state, never runs work. */
export default function DiagnosisPanel({
  runId,
  runStatus,
  caseId,
  threadId,
  compact,
}: DiagnosisPanelProps) {
  const { t } = useTranslation('eval');
  const [jobs, setJobs] = useState<Job[]>([]);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const [reportLoading, setReportLoading] = useState(false);
  const [selected, setSelected] = useState<Job | null>(null);
  const [trace, setTrace] = useState<Trace | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState(false);
  const [evidenceNode, setEvidenceNode] = useState<string | null>(null);
  const epoch = useRef(0);
  const loadSequence = useRef(0);
  const selectionSequence = useRef(0);
  const terminal = ['completed', 'failed', 'aborted'].includes(runStatus);
  const jobStatusLabel = (status: string | null) =>
    t(
      (status && ['pending', 'processing', 'success', 'error'].includes(status)
        ? `diagnosis.status.${status}`
        : 'diagnosis.value.unknown') as 'diagnosis.value.unknown',
    );
  const stateLabel = (value: unknown) => {
    const keys: Record<string, string> = {
      valid: 'diagnosis.value.valid',
      invalid: 'diagnosis.value.invalid',
      supported: 'diagnosis.value.supported',
      insufficient: 'diagnosis.value.insufficient',
      known_with_partial_trace: 'diagnosis.value.sourceKnown',
      not_applicable: 'diagnosis.value.notApplicable',
      contradicted: 'diagnosis.value.contradicted',
    };
    return t((keys[String(value)] ?? 'diagnosis.value.unknown') as 'diagnosis.value.unknown');
  };

  const loadJobs = useCallback(async () => {
    const generation = epoch.current;
    const sequence = ++loadSequence.current;
    setLoading(true);
    try {
      const response = await agentEvalService.listDiagnoses(runId);
      if (generation === epoch.current && sequence === loadSequence.current) {
        setJobs(response.filter((job): job is Job => !!job));
      }
    } catch {
      if (generation === epoch.current && sequence === loadSequence.current) setError(true);
    } finally {
      if (generation === epoch.current && sequence === loadSequence.current) setLoading(false);
    }
  }, [runId]);

  useEffect(() => {
    epoch.current++;
    setJobs([]);
    setReport(null);
    setSelected(null);
    setTrace(null);
    setError(false);
    setNotice(null);
    setBusy(null);
    setReportLoading(false);
    void loadJobs();
    return () => {
      epoch.current++;
      selectionSequence.current++;
    };
  }, [loadJobs]);

  useEffect(() => {
    selectionSequence.current++;
    setSelected(null);
    setTrace(null);
    setEvidenceNode(null);
  }, [caseId, threadId]);

  const visibleJobs = jobs.filter(
    (job) =>
      (!caseId || job.scope.caseId === caseId) &&
      (threadId === undefined || job.scope.threadId === threadId),
  );
  const pending = visibleJobs.filter((job) => job.status === 'pending');
  const active = visibleJobs.some((job) => ['pending', 'processing'].includes(job.status ?? ''));
  useEffect(() => {
    if (!active) return;
    const timer = setTimeout(() => {
      void loadJobs();
    }, POLLING_MS);
    return () => clearTimeout(timer);
  }, [active, jobs, loadJobs]);

  const request = async () => {
    const generation = epoch.current;
    setBusy('request');
    setError(false);
    setNotice(null);
    try {
      const receipts = await agentEvalService.requestDiagnosis(runId);
      if (generation !== epoch.current) return;
      setNotice(receipts.length === 0 ? 'diagnosis.noEligibleCases' : 'diagnosis.requested');
      setReport(null);
      await loadJobs();
    } catch {
      if (generation === epoch.current) setError(true);
    } finally {
      if (generation === epoch.current) setBusy(null);
    }
  };

  const process = async (ids: string[]) => {
    const generation = epoch.current;
    setBusy('process');
    setError(false);
    setNotice(null);
    setReport(null);
    try {
      for (const id of ids.slice(0, MAX_PROCESS_BATCH)) {
        if (generation !== epoch.current) break;
        await agentEvalService.processDiagnosis(id);
      }
    } catch {
      if (generation === epoch.current) setError(true);
    } finally {
      if (generation === epoch.current) {
        await loadJobs();
        setBusy(null);
      }
    }
  };

  const fetchReport = async () => {
    const generation = epoch.current;
    setReportLoading(true);
    setError(false);
    try {
      const response = await agentEvalService.getDiagnosisReport(runId);
      if (generation === epoch.current) setReport(response);
    } catch {
      if (generation === epoch.current) setError(true);
    } finally {
      if (generation === epoch.current) setReportLoading(false);
    }
  };

  const showDetail = async (job: Job) => {
    const generation = epoch.current;
    const sequence = ++selectionSequence.current;
    setSelected(job);
    setTrace(null);
    setEvidenceNode(null);
    setDetailLoading(true);
    setDetailError(false);
    try {
      const [current, input] = await Promise.all([
        agentEvalService.getDiagnosis(job.id),
        agentEvalService.getDiagnosisTrace(job.id),
      ]);
      if (generation === epoch.current && sequence === selectionSequence.current) {
        setSelected(current);
        setTrace(input);
      }
    } catch {
      if (generation === epoch.current && sequence === selectionSequence.current)
        setDetailError(true);
    } finally {
      if (generation === epoch.current && sequence === selectionSequence.current)
        setDetailLoading(false);
    }
  };

  const closeDetail = () => {
    selectionSequence.current++;
    setSelected(null);
    setTrace(null);
  };
  const representative = (group: Record<string, unknown>, kind: 'typical' | 'debug' | 'worst') => {
    const pointer = record(record(group.representatives)[kind]);
    const text = pointer.trajectoryId ?? group[`${kind}Trace`];
    if (typeof text !== 'string') return null;
    const indexedIds = new Set(
      (report?.auditIndex ?? [])
        .filter((item) => item.trajectoryId === pointer.trajectoryId)
        .map((item) => item.jobId),
    );
    const matches = visibleJobs.filter(
      (job) =>
        indexedIds.has(job.id) &&
        typeof pointer.trajectoryId === 'string' &&
        typeof pointer.inputDigest === 'string' &&
        job.trajectoryId === pointer.trajectoryId &&
        job.inputDigest === pointer.inputDigest &&
        job.scope.runId === pointer.runId &&
        job.scope.caseId === pointer.caseId &&
        job.scope.threadId === pointer.threadId,
    );
    return (
      <p key={kind}>
        {t(`diagnosis.representative.${kind}`)}:{' '}
        {matches.length === 1 ? (
          <Button onClick={() => void showDetail(matches[0])}>{text}</Button>
        ) : (
          text
        )}
      </p>
    );
  };
  const result = selected?.result;
  const reviewed = result?.audit?.reviewVersion === 2;
  const semantic = result?.semanticExecution;
  const chosenNode = trace?.nodes.find((node) => node.id === evidenceNode);
  const container = (
    <Card title={t('diagnosis.title')}>
      <p>{t('diagnosis.description')}</p>
      {caseId && <p>{t('diagnosis.caseScopeHint')}</p>}
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginBottom: 12 }}>
        {!caseId && (
          <Button disabled={!terminal || !!busy} loading={busy === 'request'} onClick={request}>
            {t('diagnosis.request')}
          </Button>
        )}
        <Button
          disabled={!terminal || !!busy || pending.length === 0}
          loading={busy === 'process'}
          onClick={() => process(pending.map((job) => job.id))}
        >
          {t('diagnosis.processBatch')}
        </Button>
        <Button
          disabled={!!busy}
          loading={loading}
          onClick={() => {
            setError(false);
            void loadJobs();
          }}
        >
          {t('diagnosis.refresh')}
        </Button>
        {!caseId && (
          <Button disabled={!!busy} loading={reportLoading} onClick={fetchReport}>
            {t('diagnosis.runReport')}
          </Button>
        )}
      </div>
      {!terminal && <p>{t('diagnosis.waitForRun')}</p>}
      {error && <Alert showIcon message={t('diagnosis.error')} type="error" />}
      {notice && <Alert showIcon message={t(notice as 'diagnosis.requested')} type="info" />}
      {!visibleJobs.length && !loading && <p>{t('diagnosis.empty')}</p>}
      {visibleJobs.length > 0 && (
        <div style={{ overflowX: 'auto' }}>
          <table aria-label={t('diagnosis.jobs')} style={{ width: '100%', textAlign: 'left' }}>
            <thead>
              <tr>
                <th>{t('diagnosis.case')}</th>
                <th>{t('diagnosis.thread')}</th>
                <th>{t('diagnosis.status')}</th>
                <th>{t('diagnosis.actions')}</th>
              </tr>
            </thead>
            <tbody>
              {visibleJobs.map((job) => (
                <tr key={job.id}>
                  <td>{job.scope.caseId}</td>
                  <td>{job.scope.threadId ?? '—'}</td>
                  <td>
                    <Tag>{jobStatusLabel(job.status)}</Tag>
                    {job.status === 'success' && !job.result?.audit && (
                      <Tag>{t('diagnosis.unreviewed')}</Tag>
                    )}
                  </td>
                  <td>
                    <Button size="small" onClick={() => showDetail(job)}>
                      {t('diagnosis.details')}
                    </Button>
                    {job.status === 'pending' && (
                      <Button
                        size="small"
                        disabled={!terminal || !!busy}
                        onClick={() => process([job.id])}
                      >
                        {t('diagnosis.processOne')}
                      </Button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {report && (
        <section aria-label={t('diagnosis.runReport')} style={{ marginTop: 16 }}>
          <h3>{t('diagnosis.runReport')}</h3>
          <p>
            {t('diagnosis.confirmedEvents')}: {report.summary.uniqueEvents} ·{' '}
            {t('diagnosis.executionTasks')}: {amount(report.summary.executionTasks)} ·{' '}
            {t('diagnosis.businessCases')}: {amount(report.summary.distinctBusinessCaseIds)} ·{' '}
            {t('diagnosis.patterns')}: {report.summary.patterns}
          </p>
          {(report.jobCounts.pending > 0 || report.jobCounts.processing > 0) && (
            <p>{t('diagnosis.reportIncomplete')}</p>
          )}
          {report.skipped.some((item) => item.code === 'legacy_unreviewed') && (
            <Alert message={t('diagnosis.legacyHint')} type="warning" />
          )}
          {report.summary.uniqueEvents === 0 && <p>{t('diagnosis.noConfirmedEvents')}</p>}
          <p>
            {t('diagnosis.skipped')}: {report.skipped.length} · {t('diagnosis.errors')}:{' '}
            {report.errors.length}
          </p>
          {report.groups.map((group, index) => (
            <div key={index} style={{ borderTop: '1px solid #ddd', paddingTop: 8 }}>
              <strong>{String(record(group.pattern).tool ?? '—')}</strong>
              <p>
                {t('diagnosis.events')}: {amount(group.uniqueEvents)} · {t('diagnosis.severity')}:{' '}
                {group.severityKnown !== true ? t('diagnosis.unrated') : amount(group.maxSeverity)}{' '}
                · {t('diagnosis.unknownRecovery')}: {amount(group.unknownRecoveryEvents)}
              </p>
              <p>{t('diagnosis.rootUnknown')}</p>
              {(['typical', 'debug', 'worst'] as const).map((kind) => representative(group, kind))}
            </div>
          ))}
          {(report.skipped.length > 0 || report.errors.length > 0) && (
            <details>
              <summary>{t('diagnosis.analysisDetails')}</summary>
              <pre style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>
                {JSON.stringify({ skipped: report.skipped, errors: report.errors }, null, 2)}
              </pre>
            </details>
          )}
        </section>
      )}
      <Drawer
        open={!!selected}
        title={t('diagnosis.singleReport')}
        width={720}
        onClose={closeDetail}
      >
        {selected && (
          <p>
            {t('diagnosis.status')}: {jobStatusLabel(selected.status)}
          </p>
        )}
        {detailLoading && <p role="status">{t('diagnosis.loading')}</p>}
        {detailError && <Alert message={t('diagnosis.error')} type="error" />}
        {selected?.status === 'error' && <Alert message={t('diagnosis.taskError')} type="error" />}
        {result && !reviewed && <Alert message={t('diagnosis.legacyHint')} type="warning" />}
        {result && (
          <>
            <p>{t('diagnosis.rootUnknown')}</p>
            <section aria-label={t('diagnosis.semantic.title')}>
              <h3>{t('diagnosis.semantic.title')}</h3>
              <p>
                {semantic
                  ? t(`diagnosis.semantic.${semantic.status}` as 'diagnosis.semantic.completed')
                  : t('diagnosis.semantic.notRecorded')}
              </p>
              {semantic && (
                <p>
                  {t('diagnosis.semantic.model')}: {semantic.provider} / {semantic.model} ·{' '}
                  {t('diagnosis.semantic.attempts')}: {semantic.attempts}
                </p>
              )}
            </section>
            <h3>{reviewed ? t('diagnosis.accepted') : t('diagnosis.unreviewed')}</h3>
            {result.observations.length === 0 && <p>{t('diagnosis.noConfirmedEvents')}</p>}
            {result.observations.map((observation, index) => (
              <div key={index}>
                <p>{observation.summary}</p>
                {observation.comparison && (
                  <dl>
                    <dt>{t('diagnosis.comparison.key')}</dt>
                    <dd>{observation.comparison.key}</dd>
                    <dt>{t('diagnosis.comparison.expected')}</dt>
                    <dd>
                      <code>{JSON.stringify(observation.comparison.expected)}</code>
                    </dd>
                    <dt>{t('diagnosis.comparison.actual')}</dt>
                    <dd>
                      <code>{JSON.stringify(observation.comparison.actual)}</code>
                    </dd>
                  </dl>
                )}
                {observation.evidenceRefs.map((ref, refIndex) => (
                  <div key={refIndex}>
                    <Button type="link" onClick={() => setEvidenceNode(ref.nodeId)}>
                      {ref.nodeId} · {ref.field}
                    </Button>
                    <pre style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>
                      {ref.quote}
                    </pre>
                  </div>
                ))}
              </div>
            ))}
            {result.audit?.reviews.map((review, index) => (
              <section key={index}>
                <h3>
                  {t('diagnosis.review')} {index + 1}:{' '}
                  {review.decision === 'supported'
                    ? t('diagnosis.accepted')
                    : t('diagnosis.notAccepted')}
                </h3>
                <p>{t('diagnosis.reviewMeaning')}</p>
                <dl>
                  {(
                    ['existence', 'source', 'localSupport', 'causalSupport', 'global'] as const
                  ).map((dimension) => (
                    <div key={dimension}>
                      <dt>
                        {t(`diagnosis.dimension.${dimension}` as 'diagnosis.dimension.existence')}
                      </dt>
                      <dd>
                        {dimension === 'global'
                          ? review.global.complete
                            ? t('diagnosis.complete')
                            : t('diagnosis.partial')
                          : stateLabel(review[dimension])}
                      </dd>
                    </div>
                  ))}
                </dl>
                {review.issues.length > 0 && (
                  <pre style={{ whiteSpace: 'pre-wrap' }}>{review.issues.join('\n')}</pre>
                )}
                <details>
                  <summary>{t('diagnosis.candidate')}</summary>
                  <pre style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>
                    {JSON.stringify(review.candidate, null, 2)}
                  </pre>
                </details>
              </section>
            ))}
            {chosenNode && (
              <section aria-label={t('diagnosis.originalNode')}>
                <h3>{t('diagnosis.originalNode')}</h3>
                <p>{chosenNode.sourcePointer}</p>
                <pre style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>
                  {JSON.stringify(chosenNode, null, 2)}
                </pre>
              </section>
            )}
          </>
        )}
      </Drawer>
    </Card>
  );
  return compact ? (
    <details style={{ padding: '8px 16px', flexShrink: 0, maxHeight: 300, overflow: 'auto' }}>
      <summary>{t('diagnosis.title')}</summary>
      {container}
    </details>
  ) : (
    container
  );
}
