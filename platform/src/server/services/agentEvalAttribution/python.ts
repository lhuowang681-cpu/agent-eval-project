import { spawn } from 'node:child_process';
import { readFile, readdir } from 'node:fs/promises';
import { resolve } from 'node:path';
import { z } from 'zod';

import {
  AttributionError,
  confirmedObservationSchema,
  dimensionReviewSchema,
  digest,
  MAX_TRACE_BYTES,
  trajectorySchema,
  validateDiagnostic,
} from './contracts';
import type { Diagnostic, Trajectory } from './contracts';

const scriptDirectory = () => resolve(process.cwd(), 'scripts/eval-attribution');
export function getReviewEngine() {
  const engine = process.env.EVAL_ATTRIBUTION_REVIEW_ENGINE ?? 'five_dimensions';
  if (engine !== 'five_dimensions' && engine !== 'legacy')
    throw new AttributionError('invalid_review_engine', 'Select five_dimensions or legacy');
  return engine;
}
/** Code fingerprint makes results from different rule/reviewer versions different jobs. */
export async function getEngineRevision() {
  const directory = scriptDirectory();
  const files = (await readdir(directory))
    .filter((name) => name.endsWith('.py') && !name.startsWith('test_'))
    .sort();
  const sources = await Promise.all(
    files.map(async (name) => [name, await readFile(resolve(directory, name), 'utf8')]),
  );
  const runtimeFiles = [
    'src/server/services/agentEvalAttribution/contracts.ts',
    'src/server/services/agentEvalAttribution/semantic.ts',
    'src/server/services/agentEvalAttribution/python.ts',
    'src/server/services/agentEvalAttribution/index.ts',
    'packages/model-runtime/src/types/structureOutput.ts',
    'packages/model-runtime/src/core/openaiCompatibleFactory/index.ts',
  ];
  const runtimeSources = await Promise.all(
    runtimeFiles.map(async (name) => [name, await readFile(resolve(process.cwd(), name), 'utf8')]),
  );
  return digest({ sources, runtimeSources, reviewEngine: getReviewEngine() });
}

export interface PythonOptions {
  executable?: string;
  timeoutMs?: number;
}

/** Local fixed program + bounded JSON pipes. No shell, credentials, dotenv, arbitrary path or network service. */
async function runProgram<T>(
  input: unknown,
  options: PythonOptions,
  script: 'adapter.py' | 'analysis_cli.py' | 'semantic_review_cli.py',
  maxBytes: number,
  validate: (value: unknown) => T,
): Promise<T> {
  const serialized = JSON.stringify(input);
  if (Buffer.byteLength(serialized) > maxBytes)
    throw new AttributionError('trace_too_large', 'Input exceeds the subprocess contract limit');
  const timeoutMs = options.timeoutMs ?? 15_000;
  if (!Number.isInteger(timeoutMs) || timeoutMs < 100 || timeoutMs > 30_000)
    throw new AttributionError(
      'invalid_timeout',
      'Python deadline must be an integer between 100 and 30000 ms',
    );
  const directory = scriptDirectory();
  const environment: Record<string, string | undefined> = {
    PYTHONIOENCODING: 'utf-8',
    PYTHONNOUSERSITE: '1',
    PYTHONDONTWRITEBYTECODE: '1',
    EVAL_ATTRIBUTION_REVIEW_ENGINE: getReviewEngine(),
  };
  for (const name of ['PATH', 'SystemRoot', 'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'PATHEXT']) {
    if (process.env[name]) environment[name] = process.env[name];
  }
  const executable = options.executable ?? process.env.EVAL_ATTRIBUTION_PYTHON ?? 'python';
  return new Promise<T>((resolveResult, reject) => {
    let settled = false;
    let outputBytes = 0;
    let stderrBytes = 0;
    const output: Buffer[] = [];
    const child = spawn(executable, ['-E', '-s', '-X', 'utf8', resolve(directory, script)], {
      // The app globally augments ProcessEnv with required browser-only flags. A child
      // process deliberately receives a smaller, credential-free environment instead.
      cwd: directory,
      env: environment as NodeJS.ProcessEnv,
      shell: false,
      windowsHide: true,
      stdio: ['pipe', 'pipe', 'pipe'],
    });
    const fail = (code: string, message: string) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      child.kill();
      reject(new AttributionError(code, message));
    };
    const timer = setTimeout(
      () => fail('python_timeout', 'Python attribution exceeded its bounded execution deadline'),
      timeoutMs,
    );
    child.on('error', () =>
      fail(
        'python_spawn',
        'Python executable could not be started; configure EVAL_ATTRIBUTION_PYTHON',
      ),
    );
    child.stdin.on('error', () => fail('python_stdin', 'Python attribution input pipe failed'));
    child.stdout.on('data', (chunk: Buffer) => {
      outputBytes += chunk.length;
      if (outputBytes > maxBytes)
        fail('python_output_limit', 'Python attribution output exceeded 1 MiB');
      else output.push(chunk);
    });
    child.stderr.on('data', (chunk: Buffer) => {
      stderrBytes += chunk.length;
      if (stderrBytes > 32 * 1024)
        fail('python_stderr_limit', 'Python attribution diagnostic output exceeded its limit');
    });
    child.on('close', (code) => {
      if (settled) return;
      clearTimeout(timer);
      if (code !== 0) {
        fail('python_exit', `Python attribution exited unsuccessfully (code=${code ?? 'signal'})`);
        return;
      }
      try {
        const parsed: unknown = JSON.parse(Buffer.concat(output).toString('utf8'));
        const diagnostic = validate(parsed);
        settled = true;
        resolveResult(diagnostic);
      } catch (error) {
        fail(
          error instanceof AttributionError ? error.code : 'python_contract',
          'Python output failed JSON, schema, identity or evidence validation',
        );
      }
    });
    child.stdin.end(serialized, 'utf8');
  });
}

export async function runPython(
  input: Trajectory,
  options: PythonOptions = {},
): Promise<Diagnostic> {
  trajectorySchema.parse(input);
  return runProgram(input, options, 'adapter.py', MAX_TRACE_BYTES, (value) => {
    const diagnostic = validateDiagnostic(value, input);
    if (diagnostic.jobExecution.status !== 'completed')
      throw new AttributionError('python_analyzer', 'Python analyzer reported an execution error');
    return diagnostic;
  });
}

export async function runPythonAnalysis<T>(
  input: unknown,
  validate: (value: unknown) => T,
  options: PythonOptions = {},
): Promise<T> {
  return runProgram(input, options, 'analysis_cli.py', 16 * MAX_TRACE_BYTES, validate);
}

const semanticReviewSchema = z
  .object({
    schemaVersion: z.literal(2),
    observations: z.array(confirmedObservationSchema).max(8),
    reviews: z.array(dimensionReviewSchema).max(8),
  })
  .strict();

export async function runSemanticReview(
  input: Trajectory,
  candidate: unknown,
  options: PythonOptions = {},
) {
  trajectorySchema.parse(input);
  return runProgram(
    { trajectory: input, candidate },
    options,
    'semantic_review_cli.py',
    MAX_TRACE_BYTES,
    (value) => semanticReviewSchema.parse(value),
  );
}
