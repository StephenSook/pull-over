import { defineConfig } from 'vitest/config';

export default defineConfig({
  test: {
    include: ['shared/**/*.test.ts', 'site/**/*.test.ts', 'dash/**/*.test.ts', 'tests/**/*.test.ts'],
    environment: 'node',
  },
});
