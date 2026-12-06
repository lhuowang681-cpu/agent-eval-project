/** Real PG + persisted messages + tRPC caller + real fixed Python analyzer.
 * From platform/: node --import tsx --require ../experiments/postgres-acceptance/integration/validator-compat.cjs ../scripts/diagnosis_pg_e2e.ts
 * No Shadow runner, model, HTTP supplier, or mocked database is involved.
 */
import assert from 'node:assert/strict';
import { randomUUID } from 'node:crypto';
import { mkdir, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';

import { and, eq, sql } from '../platform/node_modules/drizzle-orm';
import { getServerDB } from '../platform/packages/database/src/core/db-adaptor';
import * as schema from '../platform/packages/database/src/schemas';
import { agentEvalExternalRouter } from '../platform/src/server/routers/lambda/agentEvalExternal';
import { AgentEvalAttributionService } from '../platform/src/server/services/agentEvalAttribution';
import { evidenceText } from '../platform/src/server/services/agentEvalAttribution/contracts';

const DATABASE = 'postgresql://postgres@127.0.0.1:15436/diagnosis_integration_20261206';
const ROOT = resolve(process.cwd(), '..');
const OUTPUT = resolve(ROOT, 'docs/diagnosis/results');

const SCENARIOS = [
  'normal_passed',
  'normal_quality_failed',
  'explicit_partial',
  'multi_rejected_and_orphan',
  'recovered_passed',
  'recovered_quality_failed',
  'insufficient_orphan',
  'worker_failure',
  'lease_reclaim',
  'provider_error',
  'format_duplicate',
  'structured_comparison',
] as const;
type Scenario = (typeof SCENARIOS)[number] | 'legacy_rollback' | 'batch_case_a' | 'batch_case_b';

interface SeededCase {
  name: Scenario;
  runId: string;
  datasetId: string;
  caseId: string;
  threadId: string;
  topicId: string;
  passed: boolean;
}
interface Report {
  runId: string;
  summary: { uniqueEvents: number; patterns: number };
  events: Array<Record<string, unknown>>;
  groups: Array<Record<string, unknown>>;
  skipped: Array<{ code: string; itemIndex?: number }>;
  errors: Array<Record<string, unknown>>;
  jobCounts: { total: number; success: number; error: number; pending: number; processing: number };
  jobs: Array<Record<string, unknown>>;
  rootCause: null;
  moduleId: null;
}

async function main() {
  assert.equal(process.env.DATABASE_URL, DATABASE, 'Dedicated integration database required');
  assert.equal(
    process.env.EVAL_ATTRIBUTION_REVIEW_ENGINE,
    undefined,
    'Verify the actual default engine, not an explicit override',
  );
  assert.notEqual(process.env.EVAL_ATTRIBUTION_SEMANTIC_ENABLED, '1', 'No LLM inference permitted');
  assert.ok(process.env.EVAL_ATTRIBUTION_PYTHON, 'Explicit local Python interpreter required');
  assert.equal(process.env.DATABASE_DRIVER, 'node');
  const db = await getServerDB();
  const userId = `diagnosis-e2e-${randomUUID()}`;
  await db.insert(schema.users).values({ id: userId });
  const caller = agentEvalExternalRouter.createCaller({
    headers: new Headers(),
    userAgent: 'isolated-diagnosis-acceptance',
    userId,
  } as Parameters<typeof agentEvalExternalRouter.createCaller>[0]);
  const [benchmark] = await db
    .insert(schema.agentEvalBenchmarks)
    .values({
      identifier: userId,
      isSystem: false,
      name: 'Controlled integration fixture',
      rubrics: [],
      userId,
    })
    .returning();

  async function seed(name: Scenario, sharedRun?: SeededCase): Promise<SeededCase> {
    const passed = name === 'normal_passed' || name === 'recovered_passed';
    const [dataset] = sharedRun
      ? [{ id: sharedRun.datasetId }]
      : await db
          .insert(schema.agentEvalDatasets)
          .values({
            benchmarkId: benchmark.id,
            evalMode: 'contains',
            identifier: `${name}-${userId}`,
            name,
            userId,
          })
          .returning();
    const [testCase] = await db
      .insert(schema.agentEvalTestCases)
      .values({
        content: {
          input: 'Look up the order status using the available local tools.',
          expected: 'pending',
        },
        datasetId: dataset.id,
        userId,
      })
      .returning();
    const score = passed ? 1 : 0;
    const rubricScores = [{ rubricId: 'unchanged-judge-receipt', score }];
    const [run] = sharedRun
      ? [{ id: sharedRun.runId }]
      : await db
          .insert(schema.agentEvalRuns)
          .values({
            config: { k: 2 },
            datasetId: dataset.id,
            name,
            status: 'completed',
            userId,
            metrics: {
              averageScore: score,
              failedCases: passed ? 0 : 1,
              passedCases: passed ? 1 : 0,
              passRate: score,
              totalCases: 1,
            },
          })
          .returning();
    const [topic] = await db
      .insert(schema.topics)
      .values({
        mode: 'test',
        title: name,
        trigger: 'eval',
        userId,
      })
      .returning();
    const [thread] = await db
      .insert(schema.threads)
      .values({
        metadata: {
          operationId: `operation-${run.id}`,
          passed,
          rubricScores,
          score,
          status: passed ? 'passed' : 'failed',
        },
        title: name,
        topicId: topic.id,
        type: 'eval',
        userId,
      })
      .returning();
    await db.insert(schema.agentEvalRunTopics).values({
      evalResult: { rubricScores },
      passed,
      runId: run.id,
      score,
      status: passed ? 'passed' : 'failed',
      testCaseId: testCase.id,
      topicId: topic.id,
      userId,
    });
    let parentId: string | null = null;
    let timestamp = Date.now();
    async function message(
      role: 'assistant' | 'tool' | 'user',
      content: string,
      tools?: Array<{
        apiName: string;
        arguments: string;
        id: string;
        identifier: string;
        type: 'mcp';
      }>,
    ) {
      const [row] = await db
        .insert(schema.messages)
        .values({
          content,
          createdAt: new Date((timestamp += 10)),
          parentId,
          role,
          threadId: thread.id,
          tools,
          topicId: topic.id,
          userId,
        })
        .returning();
      parentId = row.id;
      return row;
    }
    async function callResult(
      callId: string,
      failed: boolean,
      createCall = true,
      reuseCall = false,
      formattingVariant = false,
    ) {
      const args = JSON.stringify({ orderId: testCase.id, year: 2026 });
      if (createCall && !reuseCall) {
        await message('assistant', 'Calling the local order tool.', [
          {
            apiName: 'lookup',
            arguments: args,
            id: callId,
            identifier: 'orders',
            type: 'mcp',
          },
        ]);
      }
      const body = failed
        ? { error: 'service unavailable', status: 503, success: false }
        : { data: { orderId: testCase.id, status: 'pending' }, success: true };
      const row = await message(
        'tool',
        formattingVariant
          ? '{ "success": false, "status": 503, "error": "service unavailable" }'
          : JSON.stringify(body),
      );
      await db.insert(schema.messagePlugins).values({
        apiName: 'lookup',
        arguments: args,
        error: failed ? { message: 'service unavailable', status: 503 } : null,
        id: row.id,
        identifier: 'orders',
        toolCallId: callId,
        userId,
      });
    }
    await message(
      'user',
      JSON.stringify(
        name === 'structured_comparison'
          ? { parameterConstraints: { year: { allowed: [2025], closed: true } } }
          : { orderId: testCase.id, year: 2026 },
      ),
    );
    if (name === 'normal_passed' || name === 'normal_quality_failed') {
      await callResult('success-0', false);
    } else if (name === 'insufficient_orphan') {
      await callResult('orphan-0', true, false);
    } else if (name === 'multi_rejected_and_orphan') {
      await callResult('accepted-0', true);
      await callResult('conflict-1', true);
      await callResult('conflict-1', false, true, true);
      await callResult('orphan-2', true, false);
    } else if (name === 'recovered_passed' || name === 'recovered_quality_failed') {
      await callResult('retry-0', true);
      await callResult('retry-1', false);
    } else if (name === 'provider_error') {
      const row = await message('assistant', '');
      await db
        .update(schema.messages)
        .set({ error: { type: 'ProviderBizError', message: 'maximum context length exceeded' } })
        .where(eq(schema.messages.id, row.id));
    } else if (name === 'format_duplicate') {
      await callResult('format-0', true);
      await callResult('format-0', true, true, true, true);
    } else if (name === 'structured_comparison') {
      await callResult('semantic-0', false);
    } else {
      await callResult('failure-0', true);
    }
    await message(
      'assistant',
      JSON.stringify({
        orderId: testCase.id,
        status: name === 'structured_comparison' ? 'shipped' : 'pending',
      }),
    );
    return {
      caseId: testCase.id,
      datasetId: dataset.id,
      name,
      passed,
      runId: run.id,
      threadId: thread.id,
      topicId: topic.id,
    };
  }

  async function scoringSnapshot() {
    // Stable ordering avoids a false difference from PostgreSQL row order alone.
    const tables = {
      messages: await db.select().from(schema.messages).where(eq(schema.messages.userId, userId)),
      plugins: await db
        .select()
        .from(schema.messagePlugins)
        .where(eq(schema.messagePlugins.userId, userId)),
      runTopics: await db
        .select()
        .from(schema.agentEvalRunTopics)
        .where(eq(schema.agentEvalRunTopics.userId, userId)),
      runs: await db
        .select()
        .from(schema.agentEvalRuns)
        .where(eq(schema.agentEvalRuns.userId, userId)),
      threads: await db.select().from(schema.threads).where(eq(schema.threads.userId, userId)),
    };
    return JSON.stringify(
      Object.fromEntries(
        Object.entries(tables).map(([key, values]) => [
          key,
          values.sort((a, b) => JSON.stringify(a).localeCompare(JSON.stringify(b))),
        ]),
      ),
    );
  }

  const seeded: SeededCase[] = [];
  for (const name of SCENARIOS) seeded.push(await seed(name));
  const legacyCase = await seed('legacy_rollback');
  const batchFirst = await seed('batch_case_a');
  const batchSecond = await seed('batch_case_b', batchFirst);
  await db
    .update(schema.agentEvalRuns)
    .set({
      metrics: {
        averageScore: 0,
        failedCases: 2,
        passedCases: 0,
        passRate: 0,
        totalCases: 2,
      },
    })
    .where(eq(schema.agentEvalRuns.id, batchFirst.runId));
  const before = await scoringSnapshot();
  const records: Array<Record<string, unknown>> = [];
  const service = new AgentEvalAttributionService(db, userId);
  let acceptedJobId: string | undefined;

  for (const item of seeded) {
    const first = await caller.diagnosisRequest({ runId: item.runId });
    const second = await caller.diagnosisRequest({ runId: item.runId });
    assert.deepEqual(
      first.map((receipt) => receipt.id),
      second.map((receipt) => receipt.id),
    );
    assert.ok(second.every((receipt) => !receipt.created));
    let jobId: string;
    if (item.passed) {
      assert.equal(first.length, 0, 'Existing batch policy skips passed cases');
      await assert.rejects(
        service.enqueue({ caseId: item.caseId, runId: item.runId, threadId: item.threadId }),
        (error: unknown) =>
          error instanceof Error && 'code' in error && error.code === 'not_failed',
      );
      const report = (await service.reportForRun(item.runId, {
        environment: 'isolated-test',
      })) as Report;
      assert.equal(report.summary.uniqueEvents, 0);
      assert.equal(report.jobCounts.total, 0);
      records.push({
        ...item,
        batchPolicySkipped: true,
        passedCaseDirectDiagnosisRejected: true,
        report,
      });
      continue;
    } else {
      assert.equal(first.length, 1);
      jobId = first[0].id;
    }
    if (item.name === 'lease_reclaim') {
      const [task] = await db
        .select()
        .from(schema.asyncTasks)
        .where(eq(schema.asyncTasks.id, jobId));
      assert.ok(task);
      await db
        .update(schema.asyncTasks)
        .set({
          metadata: {
            ...(task.metadata as Record<string, unknown>),
            leaseToken: 'obsolete-test-lease',
          },
          status: 'processing',
          updatedAt: new Date(Date.now() - 120_000),
        })
        .where(eq(schema.asyncTasks.id, jobId));
    }
    const worker =
      item.name === 'worker_failure'
        ? new AgentEvalAttributionService(db, userId, {
            executable: resolve(OUTPUT, 'not-a-python-executable.exe'),
          })
        : service;
    const process = () =>
      item.name === 'worker_failure'
        ? worker.processJob(jobId)
        : caller.diagnosisProcess({ id: jobId });
    const claims = await Promise.all([process(), process()]);
    assert.equal(claims.filter((claim) => claim.claimed).length, 1);
    assert.equal((await process()).claimed, false);
    const job = await caller.diagnosisGet({ id: jobId });
    assert.ok(job);
    const trace = await service.getTrace(jobId);
    assert.deepEqual(job.scope, trace.scope);
    assert.equal(trace.scope.threadId, item.threadId);
    assert.equal(
      trace.coverage.complete,
      false,
      'DB message extraction does not invent provider spans',
    );
    const [persisted] = await db
      .select()
      .from(schema.asyncTasks)
      .where(eq(schema.asyncTasks.id, jobId));
    assert.ok(persisted);
    const report = (await service.reportForRun(item.runId, {
      environment: 'isolated-test',
    })) as Report;
    const routeReport = await caller.diagnosisReport({
      runId: item.runId,
      environment: 'isolated-test',
    });
    assert.deepEqual(
      routeReport.summary,
      report.summary,
      'Public report query uses the same persisted confirmed events',
    );
    assert.equal(report.runId, item.runId);
    assert.equal(report.rootCause, null);
    assert.equal(report.moduleId, null);
    if (item.name === 'worker_failure') {
      assert.equal(job.status, 'error');
      assert.equal(report.jobCounts.error, 1);
      assert.equal(report.summary.uniqueEvents, 0);
    } else {
      assert.equal(job.status, 'success');
      assert.ok(job.result?.audit);
      assert.equal(job.result.audit.engine, 'five_dimensions');
      assert.equal(job.result.diagnosis.moduleId, null);
      assert.equal(job.result.diagnosis.claimLevel, 'observation');
      const expectedEvents =
        item.name === 'insufficient_orphan' || item.name === 'normal_quality_failed'
          ? 0
          : item.name === 'structured_comparison'
            ? 2
            : 1;
      assert.equal(report.summary.uniqueEvents, expectedEvents, item.name);
      assert.equal(report.events.length, expectedEvents);
      const nodes = new Map(trace.nodes.map((node) => [node.id, node]));
      for (const observation of job.result.observations) {
        assert.equal(observation.moduleId, null);
        for (const reference of observation.evidenceRefs) {
          const node = nodes.get(reference.nodeId);
          assert.ok(node);
          assert.ok(evidenceText(node[reference.field]).includes(reference.quote));
        }
      }
      if (item.name === 'multi_rejected_and_orphan') {
        assert.ok(job.result.audit.reviews.some((review) => review.decision !== 'supported'));
        const orphan = trace.nodes.find(
          (node) => node.toolCallId === 'orphan-2' && node.role === 'tool',
        );
        assert.ok(orphan);
        assert.ok(report.events.every((event) => event.nodeId !== orphan.id));
      }
      if (item.name === 'recovered_quality_failed') {
        assert.equal(report.events[0].recovered, true);
        // The original quality evaluator failed; this does not prove that the
        // recovered execution incident caused that final quality failure.
        assert.equal(report.events[0].taskResult, 'failed');
        assert.ok(report.groups.every((group) => group.rootCause === null));
      }
      if (item.name === 'lease_reclaim') {
        assert.notEqual(
          (persisted.metadata as Record<string, unknown>).leaseToken,
          'obsolete-test-lease',
        );
        const stale = await db
          .update(schema.asyncTasks)
          .set({ status: 'error' })
          .where(
            and(
              eq(schema.asyncTasks.id, jobId),
              eq(schema.asyncTasks.status, 'processing'),
              sql`${schema.asyncTasks.metadata}->>'leaseToken' = 'obsolete-test-lease'`,
            ),
          )
          .returning({ id: schema.asyncTasks.id });
        assert.equal(stale.length, 0, 'A stale lease cannot overwrite completed work');
      }
      if (item.name === 'provider_error') {
        assert.equal(job.result.observations[0].category, 'observed_execution_failure');
        assert.ok(job.result.observations[0].evidenceRefs.some((ref) => ref.field === 'error'));
        assert.ok(
          trace.nodes.some(
            (node) => node.errorSourcePointer?.endsWith('/error') && node.role === 'assistant',
          ),
        );
      }
      if (item.name === 'format_duplicate') {
        const pointers = report.events[0].sourcePointers as Array<{ sourcePointer: string }>;
        assert.equal(new Set(pointers.map((pointer) => pointer.sourcePointer)).size, 2);
      }
      if (item.name === 'structured_comparison') {
        assert.deepEqual(
          new Set(job.result.observations.map((observation) => observation.category)),
          new Set(['parameter_task_mismatch', 'answer_tool_mismatch']),
        );
      }
      acceptedJobId ??= jobId;
    }
    records.push({
      ...item,
      jobId,
      job,
      trace,
      report,
      concurrentClaims: claims.map((claim) => claim.claimed),
    });
  }

  const batchReceipts = await caller.diagnosisRequest({ runId: batchFirst.runId });
  assert.equal(batchReceipts.length, 2);
  for (const receipt of batchReceipts) await caller.diagnosisProcess({ id: receipt.id });
  const batchReport = await caller.diagnosisReport({ runId: batchFirst.runId });
  assert.equal(batchReport.summary.uniqueEvents, 2);
  assert.equal(batchReport.summary.patterns, 1);
  assert.equal(batchReport.jobCounts.success, 2);
  assert.ok(batchReport.events.every((event) => event.environment === `run:${batchFirst.runId}`));
  records.push({ ...batchFirst, report: batchReport }, { ...batchSecond, report: batchReport });

  assert.ok(acceptedJobId);
  const other = new AgentEvalAttributionService(db, `${userId}-foreign`);
  assert.equal(await other.getJob(acceptedJobId), undefined);
  await assert.rejects(other.reportForRun(seeded[2].runId, { environment: 'isolated-test' }));
  const anonymous = agentEvalExternalRouter.createCaller({ headers: new Headers() } as Parameters<
    typeof agentEvalExternalRouter.createCaller
  >[0]);
  await assert.rejects(anonymous.diagnosisGet({ id: acceptedJobId }));
  await assert.rejects(anonymous.diagnosisReport({ runId: seeded[2].runId }));
  await assert.rejects(anonymous.diagnosisProcess({ id: acceptedJobId }));

  process.env.EVAL_ATTRIBUTION_REVIEW_ENGINE = 'legacy';
  const legacyReceipts = await caller.diagnosisRequest({ runId: legacyCase.runId });
  assert.equal(legacyReceipts.length, 1);
  await caller.diagnosisProcess({ id: legacyReceipts[0].id });
  const legacy = await caller.diagnosisGet({ id: legacyReceipts[0].id });
  assert.equal(legacy?.status, 'success');
  assert.ok(legacy.result && !legacy.result.audit);
  const legacyReport = (await service.reportForRun(legacyCase.runId, {
    environment: 'isolated-test',
  })) as Report;
  assert.equal(legacyReport.summary.uniqueEvents, 0);
  assert.ok(legacyReport.skipped.some((item) => item.code === 'legacy_unreviewed'));
  const previousFiveDimension = await caller.diagnosisGet({ id: acceptedJobId });
  assert.equal(previousFiveDimension?.result?.audit?.engine, 'five_dimensions');
  records.push({ ...legacyCase, job: legacy, report: legacyReport });
  assert.equal(
    await scoringSnapshot(),
    before,
    'Original score/Judge/Run/Thread/message rows must remain unchanged',
  );
  await mkdir(OUTPUT, { recursive: true });
  const receipt = {
    cases: records.length,
    checks: {
      accessIsolation: true,
      duplicateAndLeaseProtection: true,
      fiveDimensionDefaultConfiguration: true,
      publicProcessMutation: true,
      structuredComparisonsNoInference: true,
      canonicalJsonDuplicateWithBothSourcePointers: true,
      sameRunMultiCaseBatchGrouping: true,
      legacyRollbackQueryAndReport: true,
      partialCoverageLocalSupport: true,
      rejectedOrphanAndConflictingResultNotReported: true,
      scoreJudgeRunThreadMessagesUnchanged: true,
    },
    database: 'Real isolated PostgreSQL; synthetic seeded persisted messages',
    engineBoundary:
      'Default five_dimensions; semantic LLM disabled; explicit legacy rollback separately verified',
    inferenceCalls: 0,
    paidRequests: 0,
    records,
    transport: 'real tRPC server-side caller and service; not browser/HTTP UI',
    timeoutScope:
      'This E2E covers real Python launch failure; timeout boundary is separately covered by Python bridge regression.',
    sourceScope:
      'Persisted orphan tool results retain source=unknown and must produce zero events. Known-source/no-call local support is verified separately by direct Python contract tests; this PG harness never fabricates trusted source metadata.',
  };
  await writeFile(resolve(OUTPUT, 'pg-convergence-e2e.json'), JSON.stringify(receipt, null, 2));
  console.log(
    JSON.stringify({
      status: 'passed',
      cases: records.length,
      output: resolve(OUTPUT, 'pg-convergence-e2e.json'),
    }),
  );
}

main()
  .then(() => process.exit(0))
  .catch(async (error) => {
    await mkdir(OUTPUT, { recursive: true });
    await writeFile(
      resolve(OUTPUT, 'pg-convergence-e2e-error.json'),
      JSON.stringify(
        {
          errorType: error instanceof Error ? error.name : 'Unknown',
          message: error instanceof Error ? error.message : String(error),
          stack: error instanceof Error ? error.stack : undefined,
        },
        null,
        2,
      ),
    );
    console.error(error);
    process.exit(1);
  });
