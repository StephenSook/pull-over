import { spawnSync } from 'node:child_process';
import { mkdtempSync, readdirSync, rmSync } from 'node:fs';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { expect, it } from 'vitest';

it.each(['ONLY_BROWSER', 'ONLY_VP', 'ONLY_PAGE'])('rejects an unknown %s before launching a browser or writing a report', (key) => {
  const out = mkdtempSync(join(tmpdir(), 'pull-over-shots-'));
  try {
    const result = spawnSync(process.execPath, ['scripts/shots.mjs'], {
      env: { ...process.env, OUT: out, ONLY_BROWSER: '', ONLY_VP: '', ONLY_PAGE: '', [key]: 'typo' },
      encoding: 'utf8',
    });
    expect(result.status).toBe(1);
    expect(result.stderr).toContain(key);
    expect(readdirSync(out)).toEqual([]);
  } finally {
    rmSync(out, { recursive: true });
  }
});
