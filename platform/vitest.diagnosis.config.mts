import { resolve } from 'node:path';
import { defineConfig, mergeConfig } from 'vitest/config';

import base from './vitest.config.mts';

/** Execute the evaluation/diagnosis suites with the installed genuine pgvector extension. */
export default mergeConfig(
  base,
  defineConfig({
    resolve: {
      alias: [
        {
          find: '@electric-sql/pglite/vector',
          replacement: resolve(
            __dirname,
            'node_modules/@electric-sql/pglite-pgvector/dist/index.js',
          ),
        },
      ],
    },
    test: {
      environment: 'node',
      maxWorkers: 2,
      testTimeout: 20_000,
      hookTimeout: 60_000,
      include: [
        'src/server/services/agentEvalAttribution/**/*.test.ts',
        'src/server/services/agentEvalRun/**/*.test.ts',
        'packages/eval-rubric/**/*.test.ts',
      ],
    },
  }),
);
