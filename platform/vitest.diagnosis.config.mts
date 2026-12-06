import { resolve } from 'node:path';
import { existsSync } from 'node:fs';
import { defineConfig, mergeConfig } from 'vitest/config';

import base from './vitest.config.mjs';

const installedReplicate = resolve(
  __dirname,
  'node_modules/.pnpm/replicate@1.4.0/node_modules/replicate/index.js',
);

// Root frontend excludes all packages. The service/score acceptance explicitly
// includes eval-rubric, so keep the other exclusions but remove that blanket.
const serviceBase = {
  ...base,
  test: {
    ...base.test,
    exclude: base.test?.exclude?.filter((entry) => entry !== '**/packages/**'),
  },
};

/** Execute the evaluation/diagnosis suites with the installed genuine pgvector extension. */
export default mergeConfig(
  serviceBase,
  defineConfig({
    resolve: {
      alias: [
        {
          find: /^@lobechat\/business-model-runtime$/,
          replacement: resolve(__dirname, 'packages/business/model-runtime/src/index.ts'),
        },
        // This genuine SDK is installed in the reused pnpm store but its root
        // link is missing locally. No provider is mocked or called by this alias.
        ...(existsSync(installedReplicate)
          ? [{ find: /^replicate$/, replacement: installedReplicate }]
          : []),
        {
          find: '@lobechat/database/test-utils',
          replacement: resolve(__dirname, 'packages/database/tests/test-utils.ts'),
        },
        {
          find: '@lobechat/database/schemas',
          replacement: resolve(__dirname, 'packages/database/src/schemas/index.ts'),
        },
        {
          find: /^@lobechat\/database$/,
          replacement: resolve(__dirname, 'packages/database/src/index.ts'),
        },
        {
          find: '@lobechat/model-runtime/vertexai',
          replacement: resolve(__dirname, 'packages/model-runtime/src/providers/vertexai/index.ts'),
        },
        {
          find: '@lobechat/model-runtime',
          replacement: resolve(__dirname, 'packages/model-runtime/src/index.ts'),
        },
        {
          find: '@lobechat/eval-rubric',
          replacement: resolve(__dirname, 'packages/eval-rubric/src/index.ts'),
        },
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
      setupFiles: [resolve(__dirname, 'tests/diagnosis.offline.setup.ts')],
      environment: 'node',
      maxWorkers: 2,
      testTimeout: 20_000,
      hookTimeout: 60_000,
      include: [
        'src/server/services/agentEvalAttribution/**/*.test.ts',
        'src/server/services/agentEvalRun/**/*.test.ts',
        'src/server/services/aiAgent/**/*.test.ts',
        'packages/eval-rubric/**/*.test.ts',
      ],
    },
  }),
);
