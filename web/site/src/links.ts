/**
 * Links into the code on GitHub. Evidence links are pinned to a full commit,
 * so the file a page points at is the file it describes, whatever the
 * branch it was made on.
 */
export const REPO = 'https://github.com/StephenSook/pull-over';

const FULL_SHA = /^[0-9a-f]{40}$/;
const PLAIN_PATH = /^[\w-][\w .-]*(\/[\w-][\w .-]*)*$/;

export function repoCommit(sha: string): string | null {
  return FULL_SHA.test(sha) ? `${REPO}/commit/${sha}` : null;
}

export function repoBlob(sha: string, path: string): string | null {
  if (!FULL_SHA.test(sha) || !PLAIN_PATH.test(path) || path.split('/').includes('..')) return null;
  return `${REPO}/blob/${sha}/${path.split('/').map(encodeURIComponent).join('/')}`;
}
