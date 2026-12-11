import { byId, h } from '../../../shared/dom';
import content from '../content/app.json';

function isHttps(url: string): boolean {
  try {
    return url !== '' && new URL(url).protocol === 'https:';
  } catch {
    return false;
  }
}

/** Store links come from content/app.json. An empty url is shown as not published. */
export function startApp(): void {
  const list = byId('app-stores');
  for (const store of content.stores) {
    const li = h('li', '');
    if (isHttps(store.url)) {
      const a = h('a', 'btn btn--signal btn--big', store.action);
      a.href = store.url;
      a.rel = 'noopener';
      li.append(a);
    } else {
      const off = h('span', 'btn btn--big', `${store.name}: not published yet`);
      off.setAttribute('aria-disabled', 'true');
      li.append(off);
    }
    list.append(li);
  }
}
