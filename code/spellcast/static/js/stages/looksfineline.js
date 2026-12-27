// The line under a doubt in a stage's panel: "Looks fine" ticks it off, then "You ticked this off" and "Show again"
// (looksfine.js). One button for both, so the keyboard stays on it.

import { replaceProp } from '../actions.js';
import { api, propApi } from '../api.js';
import { h } from '../dom.js';
import { icon } from '../icons.js';
import { getProp, projectId } from '../store.js';
import { attempt } from '../ui.js';
import { tickedOff } from './looksfine.js';

/**
 * {el, sync(prop, doubts, words)} for `stage`. doubts: the prop's ([{id, of}], looksfine.js) while its result is
 * finished, else [] (the line hides). words: the doubt itself, where the panel does not say it elsewhere.
 */
export function looksFineLine(stage) {
  const warned = h('span');
  const warning = h('div', { class: 'sv-warning' }, icon('alert'), warned);
  const note = h('span', { class: 'sv-looks-note' }, 'You ticked this off.');
  const button = h('button', { type: 'button', class: 'btn ghost small', onclick: () => press() });
  const el = h('div', { class: 'sv-looks', hidden: true }, warning, h('div', { class: 'sv-looks-row' }, note, button));
  let prop = null;
  let doubts = [];
  let sending = false;    // one press at a time (the button is not disabled: it would lose the keyboard)

  async function press() {
    if (sending) return;
    sending = true;
    const project = projectId();
    const ticks = tickedOff(getProp(prop.id) || prop, stage, doubts) ? null
      : Object.fromEntries(doubts.map(({ id, of }) => [id, of]));
    await attempt(async () => {
      const answer = await api('PATCH', propApi(project, prop.id), { looks_fine: { [stage]: ticks } });
      if (projectId() === project) replaceProp(answer);
    });
    sending = false;
  }

  return {
    el,
    sync(p, found, words = '') {
      prop = p;
      doubts = found;
      el.hidden = !found.length;
      if (!found.length) return;
      const ticked = tickedOff(p, stage, found);
      el.classList.toggle('ticked', ticked);
      note.hidden = !ticked;
      warning.hidden = !words;
      warned.textContent = words;
      button.textContent = ticked ? 'Show again' : 'Looks fine';
      button.title = ticked ? 'Marks this prop’s tile again, and counts it among those that need a look.'
        : 'You have looked and it is good: its tile is no longer marked, until there is a new result here.';
    },
  };
}
