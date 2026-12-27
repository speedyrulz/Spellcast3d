// "4 need a look", over the props: how many tiles of the stage on screen failed, are out of date, are doubtful or wait
// for a pick, with a button to the next one (the N key too: shell.js). It goes by the status each stage gives its tiles
// (proplist.js), so a prop that is not made yet or is being made does not count.

import { h } from '../dom.js';

/** Whether a tile with this status ({state, warning}) is worth a look. */
export const needsLook = (st) => ['error', 'stale', 'review'].includes(st?.state) || (st?.state === 'done' && !!st.warning);

/**
 * The next of `looking` (a Set of ids) after `after` in `order` (every prop's id, as listed), round to the top again;
 * from the top when `after` is none of them. null: none needs a look.
 */
export function nextToLook(order, looking, after) {
  const start = order.indexOf(after);
  for (let step = 1; step <= order.length; step++) {
    const id = order[(start + step) % order.length];
    if (looking.has(id)) return id;
  }
  return null;
}

/** The line: {el, sync(count)}, hidden while there are none. go(): the button was pressed. */
export function needsLookLine(go) {
  const words = h('span');
  const button = h('button', {
    type: 'button', class: 'btn ghost small', title: 'Show the next prop that needs a look (N)',
    'aria-label': 'Next prop that needs a look', onclick: () => go(),
  }, 'Next');
  const el = h('div', { class: 'props-look', hidden: true }, words, button);
  return {
    el,
    sync(count) {
      el.hidden = !count;
      words.textContent = count ? `${count} ${count === 1 ? 'needs' : 'need'} a look` : '';
    },
  };
}
