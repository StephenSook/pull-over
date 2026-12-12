import { byId } from '../../../shared/dom';
import { isPlaceholder, PLACEHOLDER_LABEL } from '../../../shared/replay';
import { loadReplayIndex } from '../replays';

/**
 * Shows the PLACEHOLDER notice, from the replay list itself, only if the first
 * replay is a hand-made file. The default drive is a recorded QNX run, so the
 * notice stays hidden unless a placeholder is put first in the list.
 */
export async function startJudge(): Promise<void> {
  const first = (await loadReplayIndex())?.[0];
  if (!first || !isPlaceholder(first)) return;
  const notice = byId('judge-notice');
  const strong = document.createElement('strong');
  strong.textContent = PLACEHOLDER_LABEL;
  notice.append(strong, ' The drive on this site is a hand-made file today. It shows how the screen behaves. It is not a measured result.');
  notice.hidden = false;
}
