import { describe, expect, it } from 'vitest';
import { repoBlob, repoCommit } from './links';

const SHA = '7395026e7f5e2b7b355dd69143f61e1f2fa9353e';

describe('links into the code', () => {
  it('pins a file to the commit that holds it', () => {
    expect(repoBlob(SHA, 'evidence/target/wow-green.log')).toBe(
      `https://github.com/StephenSook/pull-over/blob/${SHA}/evidence/target/wow-green.log`,
    );
  });

  it('links a commit by its full id', () => {
    expect(repoCommit(SHA)).toBe(`https://github.com/StephenSook/pull-over/commit/${SHA}`);
  });

  it('encodes each part of the path and refuses anything that is not a plain repo path', () => {
    expect(repoBlob(SHA, 'docs/a b.md')).toBe(`https://github.com/StephenSook/pull-over/blob/${SHA}/docs/a%20b.md`);
    expect(repoBlob(SHA, '../x')).toBeNull();
    expect(repoBlob(SHA, '/etc/passwd')).toBeNull();
    expect(repoBlob('main', 'docs/x.md')).toBeNull();
    expect(repoCommit('7395026')).toBeNull();
  });
});
