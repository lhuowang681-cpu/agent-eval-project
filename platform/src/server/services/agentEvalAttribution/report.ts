import { z } from 'zod';

import { AttributionError, canonicalJson } from './contracts';
import type { Diagnostic, Trajectory } from './contracts';
import { runPythonAnalysis } from './python';
import type { PythonOptions } from './python';

export interface ReportItem {
  trajectory: Trajectory;
  diagnostic: Diagnostic;
  jobId: string;
  engineRevision: string;
}
const reportSchema = z
  .object({
    schemaVersion: z.literal(1),
    summary: z
      .object({
        inputItems: z.number().int().nonnegative(),
        rawAcceptedEvents: z.number().int().nonnegative(),
        uniqueEvents: z.number().int().nonnegative(),
        patterns: z.number().int().nonnegative(),
      })
      .catchall(z.number().int().nonnegative()),
    events: z.array(z.record(z.unknown())),
    groups: z.array(z.record(z.unknown())),
    skipped: z.array(z.record(z.unknown())),
    errors: z.array(z.record(z.unknown())),
    auditIndex: z.array(z.record(z.unknown())),
    rootCause: z.null(),
    moduleId: z.null(),
    algorithmSha256: z.string().regex(/^[a-f0-9]{64}$/),
    limitations: z.array(z.string()),
  })
  .strict();
export type FailureReport = z.infer<typeof reportSchema>;

export async function buildFailureReport(
  items: ReportItem[],
  options: PythonOptions & { environment?: string } = {},
): Promise<FailureReport> {
  const scopes = new Set(
    items.map(({ trajectory }) =>
      canonicalJson([trajectory.scope.runId, trajectory.scope.caseId, trajectory.scope.threadId]),
    ),
  );
  return runPythonAnalysis(
    { items, environment: options.environment ?? null },
    (value) => {
      const report = reportSchema.parse(value);
      if (
        report.summary.inputItems !== items.length ||
        report.summary.uniqueEvents !== report.events.length ||
        report.summary.patterns !== report.groups.length
      )
        throw new AttributionError(
          'report_contract',
          'Report counts do not match its confirmed events',
        );
      for (const event of report.events) {
        if (!scopes.has(canonicalJson([event.runId, event.caseId, event.threadId])))
          throw new AttributionError(
            'report_scope',
            'Report contains an event outside the requested trajectories',
          );
      }
      if (report.groups.some((group) => group.rootCause !== null || group.moduleId !== null))
        throw new AttributionError(
          'unsupported_conclusion',
          'Patterns do not establish an originating module',
        );
      return report;
    },
    options,
  );
}
