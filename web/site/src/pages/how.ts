import { byId, h } from '../../../shared/dom';
import content from '../content/qnx.json';

const REPO = 'https://github.com/StephenSook/pull-over';

/** The QNX pieces, from content/qnx.json. A piece is WIRED only with its commit and its log. */
export function startHow(): void {
  const list = byId('qnx-list');
  for (const piece of content.pieces) {
    const wired = piece.status === 'WIRED' && piece.commit !== '' && piece.log !== '';
    const card = h('li', 'card');
    const row = h('div', 'card__row');
    row.append(
      h('h3', 'card__h', piece.name),
      h('span', `status ${wired ? 'status--wired' : 'status--planned'}`, wired ? 'WIRED' : 'PLANNED'),
    );
    card.append(row, h('p', '', piece.sentence));
    if (wired) {
      const links = h('p', '');
      const commit = h('a', 'link', 'The commit');
      commit.href = `${REPO}/commit/${encodeURIComponent(piece.commit)}`;
      const log = h('a', 'link', 'The log');
      log.href = `${REPO}/blob/main/${piece.log.split('/').map(encodeURIComponent).join('/')}`;
      links.append(commit, ' ', log);
      card.append(links);
    }
    list.append(card);
  }
}
