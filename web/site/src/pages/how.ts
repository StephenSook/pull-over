import { byId, h } from '../../../shared/dom';
import content from '../content/qnx.json';
import { repoBlob, repoCommit } from '../links';

/**
 * The QNX pieces, from content/qnx.json. A piece shows WIRED only when every
 * piece of its evidence links: the commit, and the log at the map's commit.
 */
export function startHow(): void {
  const list = byId('qnx-list');
  for (const piece of content.pieces) {
    const links = piece.evidence.map((e) => ({
      commit: repoCommit(e.commit),
      short: e.commit.slice(0, 7),
      log: repoBlob(content.map.commit, e.log),
      path: e.log,
    }));
    const wired = piece.status === 'WIRED' && links.length > 0 && links.every((l) => l.commit && l.log);
    const card = h('li', 'card');
    const row = h('div', 'card__row');
    row.append(
      h('h3', 'card__h', piece.name),
      h('span', `status ${wired ? 'status--wired' : 'status--planned'}`, wired ? 'WIRED' : 'PLANNED'),
    );
    card.append(row, h('p', '', piece.sentence));
    if (wired) {
      const ul = h('ul', 'proof');
      for (const l of links) {
        const li = h('li', '');
        const commit = h('a', 'link', `Commit ${l.short}`);
        commit.href = l.commit!;
        commit.rel = 'noopener';
        const log = h('a', 'link', l.path);
        log.href = l.log!;
        log.rel = 'noopener';
        li.append(commit, ', log ', log);
        ul.append(li);
      }
      card.append(ul);
    }
    list.append(card);
  }
}
