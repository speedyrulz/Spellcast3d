// "All Pivots": where each prop's finished model stands in its saved files. The workbench shows the model Export saves
// (common.finishedModel; the same viewer and navigation as 3D and Projection) with the Move / Rotate handles that put
// it there (placebar.js: W, E, Ctrl+Z), and a button that stands every prop on the floor (floorall.js). Nothing is
// saved here: the call to action, "Export all", goes on to Export, which saves every prop. The stage may be skipped (the
// header's "Skip"): a model then stands where it was made.

import { h } from '../dom.js';
import { getProp } from '../store.js';
import { saveHeight, savePlacement } from '../actions.js';
import { toast } from '../ui.js';
import {
  afterMove, boxFile, boxHeading, discordCorner, donateCorner, emptyState, fadeIn, finishedModel, focusBox, thumbUrl,
} from './common.js';
import { madeFor } from './exportopts.js';
import { floorAll } from './floorall.js';
import { DEFAULT_VIEW, modelPane } from './preview.js';

const PLACING = 'A model is made centred on its middle. Move or turn it with the handles on the left of the view (W, E), '
  + 'or stand it on the floor with one press: the grid is the floor of the saved files, its centre their origin. '
  + 'Ctrl+Z takes a change back. Every file saved from then on holds the model there: “Export all” below saves them.';

export const HEIGHT = 'How tall the prop stands in your game, in metres, as it is turned in the saved files; width and depth '
  + 'follow. Every GLB, FBX and OBJ saved from then on is scaled to it (an OBJ holds no unit: its numbers are metres). '
  + 'The view does not change size. Empty: the size it was made.';
export const MIN_HEIGHT = 0.001;   // the hub's limits (projects.check_height)
export const MAX_HEIGHT = 1000;

/**
 * The box for a prop's real-world height (All Pivots, and Export for a project that skipped it): saved on Enter or on
 * leaving it, emptied for the size as made; anything else goes back to the last good value. -> its element, with
 * sync(prop) showing the prop's height unless the artist is typing in it.
 */
export function heightField(propId) {
  const input = h('input', {
    class: 'input small', type: 'number', min: MIN_HEIGHT, max: MAX_HEIGHT, step: 'any', inputmode: 'decimal',
    placeholder: 'As made', 'aria-label': 'Height in the saved files, in metres',
  });
  const show = () => { input.value = String(getProp(propId)?.height_m ?? ''); };
  input.addEventListener('change', () => {
    const text = input.value.trim();
    const height = text === '' ? null : Number(text);
    // (a number box holding something that is no number reads as empty: badInput tells them apart)
    if (input.validity?.badInput || (height !== null && !(height >= MIN_HEIGHT && height <= MAX_HEIGHT))) {
      toast(`A height is a number of metres from ${MIN_HEIGHT} to ${MAX_HEIGHT}.`, 'error');
      show();
      return;
    }
    // (a height the hub did not take goes back, also in a box that still has the focus)
    saveHeight(propId, height).then(() => { if (input.value.trim() === text) show(); });
  });
  const el = h('div', { class: 'field sv-height' },
    h('label', { class: 'field-label' }, 'Height in the saved files'),
    h('div', { class: 'sv-height-box' }, input, h('span', { class: 'hint' }, 'm')),
    h('p', { class: 'hint' }, HEIGHT));
  el.sync = () => { if (document.activeElement !== input) show(); };
  el.input = input;
  return el;
}

let host = null;
let ctx = null;
let view = null;         // the prop view on screen: {key, el, update(prop), destroy()}
let shownId = null;      // the prop shown last, kept while nobody picks another
let lastView = DEFAULT_VIEW;   // the map view picked last, kept from prop to prop

function buildProp(prop) {
  const pane = modelPane({
    discord: true,
    onView: (mode) => { lastView = mode; },
    // Two lights shining down at it from above, holding still: the artist stands it on the floor here, and lights
    // that go round it would move its shadows under it.
    groundLights: true,
    // Where the prop stands in its saved files, the Move handles up from the start: this is the page for it.
    placing: {
      stage: 'pivots', id: prop.id, start: 'move', get: () => getProp(prop.id)?.placement || null,
      set: (placement) => {
        savePlacement(prop.id, placement);
        floor.sync();                   // (one prop fewer to put back, or one more)
      },
    },
  });
  const heading = boxHeading();
  const height = heightField(prop.id);
  const made = madeFor();
  const floor = floorAll({
    onMoved: () => {
      if (pane.viewer) pane.follow();
      else if (shown !== null) {        // (its model still loads: again, where the prop stands now)
        shown = null;
        update(getProp(prop.id) || prop);
      }
    },
  });
  const side = h('div', { class: 'sv-side' },
    h('div', { class: 'sv-side-scroll' }, heading, h('p', { class: 'hint sv-place-hint' }, PLACING),
      floor, height, made));
  const el = h('div', { class: 'sv sv-pivots' }, h('div', { class: 'sv-media' }, pane.el), side);

  let shown = null;
  const update = (p) => {
    heading.set(p, '', thumbUrl(p, 'projection') || thumbUrl(p, 'mesh')
      || (p.images?.chosen ? thumbUrl(p, 'images') || boxFile(p, p.images.chosen, 'images') : null));
    floor.sync();
    height.sync();
    made.sync();
    const model = finishedModel(p);
    const key = model ? model.url : 'none';
    if (key === shown) return;
    shown = key;
    if (!model) {
      pane.message(emptyState('cube', 'No 3D model yet', 'This prop becomes 3D in the 3D stage first.'));
      return;
    }
    pane.show(model.url, model.kind, { view: lastView, ...afterMove(ctx, model.snapshot) });
  };
  return { key: prop.id, el, update, destroy: () => {
    floor.destroy();
    pane.destroy();
  } };
}

function buildEmpty() {
  const el = h('div', { class: 'sv sv-pivots sv-single' },
    h('div', { class: 'sv-stagebox' }, emptyState('cube', 'Nothing to place yet', 'Make some 3D models in the 3D stage first.'),
      donateCorner(), discordCorner()));
  return { key: 'empty', el, update() {}, destroy() {} };
}

function render() {
  if (!host) return;
  const { box: prop } = focusBox(ctx, 'pivots', { previousId: shownId });
  shownId = prop?.id ?? null;
  if (view?.key !== (prop ? prop.id : 'empty')) {
    view?.destroy();
    view = prop ? buildProp(prop) : buildEmpty();
    host.replaceChildren(view.el);
    fadeIn(view.el);
  }
  if (prop) view.update(prop);
}

export default {
  id: 'pivots',
  title: 'All Pivots',
  // The call to action that leads here queues nothing: placing is the artist's, prop by prop.
  enter: {
    label: 'All Pivots',
    hover: 'Goes on to All Pivots, where you stand each model on the floor, or move and turn it, as its saved files will '
      + 'have it. Nothing is saved there yet.',
  },
  plus: null,

  mount(el, c) {
    host = el;
    ctx = c;
    render();
  },

  update(c) {
    ctx = c;
    render();
  },

  unmount() {
    view?.destroy();
    view = null;
    host = null;
  },

  // No marks on the tiles here: nothing is made in this stage.
  status: () => null,

  /** The prop the workbench shows. */
  shownId: () => shownId,

  /** Nothing is held back here: every prop may be saved as it stands. */
  ctaEnabled: () => ({ enabled: true }),
};
