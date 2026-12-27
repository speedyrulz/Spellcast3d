// The painting tools of a viewport that shows a model to paint (paint3d.js paints): Projection's baked low poly, and
// Omni-Texture's result, which brings a tool of its own (stages/maskbar.js). In the viewport's bottom-right corner, on
// a glass, the brush size, "P" (a pen's pressure sizes the brush) and "F" (it sets the paint's opacity); rising from
// that glass's right end, the tools on a glass of their own, from the top down: Orbit (no brush: the left button
// orbits again), the clone stamp, the marker (any colour: the rainbow circle opens the palette) and the stage's own
// tool if it has one - with, to its left while it is up, an x that wipes what it painted. To the glass's left, in
// two lines, how to use the tool that is up. While a tool is up the left button paints; Alt + left, the middle and the
// right button still move the camera as everywhere (viewer3d.js dragAction). Shift + moving sideways over the model
// sizes the brush, as on the Images picture. The marker and the clone stamp paint the map the view shows
// (paintstroke.js paintedMap), the marker in that map's ink - grey on roughness, metallic and AO, a normal on the
// normal map (flat until the artist picks another), a colour elsewhere -, each ink kept apart; the lit view ("All")
// paints the base colour, and a tool taken up there moves the view to "Base colour", flat - the stage keeps it for the
// prop's next models, as a view the artist picked. A view that shows no map of its own (None) is not painted; the
// hint says which views are. The hint always names the map painted.
// Ctrl+Z / Ctrl+Y take strokes back and bring them back; the painting is saved into the model's files a moment after
// each change.
//
// What differs from stage to stage comes in createPaintBar's options (each may be left out):
//   save(binding, image) -> the prop as the hub has it after the save (or null): how a painting is saved (binding:
//     {project, propId, glb}; image: paint3d.js readAll's). By default into the bake's files (saveToBake).
//   current(binding, map) -> {data, version}: the map as its file holds it now (mapOfBake, with saveToBake). A painting
//     saved whole would take away what another window painted meanwhile: the hub refuses one made on an older version
//     of the map, and the saver takes the map as it is now under the strokes first (createSaver). Left out: `save`
//     sends what cannot (Omni-Texture's patches).
//   patches: true when `save` sends readAll's patch (the texels painted alone): the models' sessions keep the files'
//     bytes to tell them (paint3d.js).
//   overlay: the stage's own tool, which paints the model's overlay (paint3d.js: one colour over the base colour, on
//     the page only, never saved): {button (its node at the column's foot: a click takes it up or puts it down; it is
//     ringed ("on") while up), colour ('#rrggbb'), hint (the first of the two lines while it is up: the second names
//     the keys, as for every tool), up() / down() (it was taken up / put down),
//     wipe (what the x beside the button does, in words: its tooltip), lost (words added to what the artist is told
//     when the graphics card is reset: the overlay went with it)}.
//   foot: a node of the stage's own at the very foot of the tools' column, under its tool (Omni-Texture's lens).
//   busy() -> true while the stage works on the model: nothing paints, no tool is taken up, Ctrl+Z / Ctrl+Y wait.
// A model that is not the stage's to paint yet is bound with `begin` (bind): no tool is up on it, and the first one
// asked for has the stage make it paintable (begin(): awaited; the stage then binds the model anew, without it) -
// that tool is up from then. Omni-Texture's: a prop's 3D model, before it has a result of its own to paint.
//   undo('undo' | 'redo') -> true when the stage took the key for a change of its own: asked when no stroke on the
//     model is the newest change to take back (Ctrl+Z), or none is there to bring back (Ctrl+Y).
//   shown() -> the bar has a model to paint, none any more, or shows another of its maps (editedmap.js goes by it).
//   changed(layer) -> a stroke, undo or redo changed 'base' or 'orm' (it is being saved) or 'overlay'; 'overlay' too
//     when a reset of the graphics card took the overlay.

import { ApiError, getBytes, propApi, putBytes } from '../api.js';
import { reloadProject, replaceProp } from '../actions.js';
import { h, isTextField } from '../dom.js';
import { icon } from '../icons.js';
import { decodePng } from '../pngread.js';
import { projectId } from '../store.js';
import { projectRef, renameDone } from '../renames.js';
import { VIEW_LABELS } from '../mapbar.js';
import { beckon } from '../shell/anim.js';
import { dialogOpen, toast } from '../ui.js';
import { isNewest, isUndoKey, undoList, undoStamp } from '../undo.js';
import { ringCursor } from './marks.js';
import {
  DEFAULT_SIZE, INKS, PAINTED_LAYERS, PAINTED_MAPS, createPressureReader, dragSize, inkOf, paintedMap, pickedOn,
  posToSize, sizeToPos,
} from './paintstroke.js';
import { undoKey } from './strokes.js';

const SAVE_DELAY = 2500;         // ms of quiet after a change before it is saved (a 4K save rewrites ~100 MB of files)
const MAX_CURSOR = 120;          // browsers draw a cursor up to 128 px; a bigger brush gets a drawn ring
const BASE = 'base';             // the layers of paint3d.js: the base colour, the other maps' (saved) ...
const OVERLAY = 'overlay';       // ... and the stage's own (its tool has its name)
const SAVED = Object.keys(PAINTED_LAYERS);
// How to use the viewport, in two lines to the left of the glass: to look around, or with a tool up.
const NAV = ['Orbit: middle or left drag · Pan: right drag', 'Zoom: wheel · F: frame'];
const KEYS = 'Shift + move sideways: brush size · Alt + drag or middle drag: orbit · Ctrl+Z: undo · Esc: put it down';
// The first line with the marker or the clone stamp up, painting the map `map` (paintedMap's).
const HINTS = {
  marker: (map, on) => `Marker on ${on}: drag on the model to paint · Alt + click: pick the ${map.ink} under the `
    + 'pointer',
  clonePick: (map, on) => `Clone stamp on ${on}: Ctrl+click the model where to copy from, then paint`,
  clone: (map, on) => `Clone stamp on ${on}: paint to copy from the + mark · Ctrl+click: copy from elsewhere`,
};
const NO_MAP = 'This view shows no map: switch to '
  + `${Object.keys(PAINTED_MAPS).map((m) => VIEW_LABELS[m]).join(', ').replace(/, ([^,]*)$/, ' or $1')} to paint`;

// The brush as the artist set it, kept from prop to prop and from stage to stage while the page is open (`inks`: the
// marker's, per ink: paintstroke.js INKS).
const brush = { tool: null, size: DEFAULT_SIZE, inks: { ...INKS }, bySize: true, byFade: false };
const pressure = createPressureReader();

// Saves under way, and bindings with changes still to save: closing the page then asks first.
const saving = new Set();
const waiting = new Set();
const savers = new WeakMap();    // a painted model's session -> its saver: one save at a time, in order
const painters = new Set();      // the painters of the models the bars are bound to now
globalThis.addEventListener?.('beforeunload', (e) => {
  if (!saving.size && !waiting.size) return;
  for (const flush of waiting) flush();
  e.preventDefault();
});

// What the artist is told when the graphics card is reset under the painting (paint3d.js never saves the emptied
// texture, and fills it with the painting saved last once the card is back).
const LOST = 'The graphics card was reset, so painting is paused until the page has it back. The painting saved last '
  + 'then shows on the model again; strokes from the last few seconds may be missing. If the model stays black or '
  + 'frozen, reload the page (F5).';
const ELSEWHERE = 'painted_elsewhere';     // the hub's "code" for a save made on an older version of the map
const TURNS = 5;                          // so often another window may be faster before the artist is told
const KEEPS_CHANGING = 'Another window keeps painting on this map, so what you painted here is not saved yet. It stays '
  + 'on the model: stop painting in the other window, then go on here.';
const UNREADABLE = (why) => 'What you painted last is not saved yet: the map as it is saved now could not be read '
  + `(${why}). Your strokes stay on the model here and are tried again with your next one.`;
const RESTORED = 'The graphics card is back: the model shows the painting saved last, and you can paint again.';

/**
 * A stroke is under way, or a painting waits to be saved or is on its way into its files: no moment to load a whole
 * model beside it (stages/thumbs.js draws the props' snapshots once this is over).
 */
export const paintingNow = () => saving.size > 0 || waiting.size > 0 || [...painters].some((p) => p.painting());

/**
 * Saves every painting that waits, one whose save failed before too -> once each is in its files or has failed again
 * (the artist is told why). For what copies a prop's files: paintingNow() then says whether something is left out.
 */
export async function savePaintings() {
  await Promise.all([...waiting].map((flush) => flush()));
  do {      // a save on its way, and the one that may follow it
    await Promise.all(saving);
    await new Promise((resolve) => setTimeout(resolve));
  } while (saving.size);
}

/** Saves a painting into the bake whose GLB is `glb` (Projection's): the hub answers with the prop. */
export function saveToBake({ project, propId, glb }, image) {
  const query = `width=${image.width}&height=${image.height}&glb=${encodeURIComponent(glb)}&map=${image.map}`
    + (image.on === undefined ? '' : `&version=${encodeURIComponent(image.on)}`);
  return putBytes(`${propApi(project, propId)}/projection/paint?${query}`, image.data, (headers) => {
    image.savedAs = headers?.get(VERSION) || undefined;
  });
}
const VERSION = 'X-Map-Version';          // the hub's name for the state a map's file is in

/** The map `map` (PAINTED_LAYERS' file) of the bake `glb` as its file holds it now -> {data: RGBA8, version}. */
export async function mapOfBake({ project, propId, glb }, map) {
  const query = `glb=${encodeURIComponent(glb)}&map=${map}`;
  const { bytes, headers } = await getBytes(`${propApi(project, propId)}/projection/paint?${query}`);
  const { data } = await decodePng(bytes);
  return { data, version: headers.get(VERSION) || undefined };
}

/** How the map a painting goes into is read, for the way it is saved (`current`: see the top of this file). */
const reader = (save) => (save === saveToBake ? mapOfBake : null);

/** What the artist is told when another window's painting came onto the model (paint3d.js takeIn's counts). */
export const takenIn = ({ both, back, forgot }) => 'Another window painted on this map too: the model has both '
  + `paintings now.${both ? ' Where both painted the same spot, yours shows.' : ''}`
  + `${back ? ' Where you took back a stroke the other window had painted over, its painting stays.' : ''}`
  + `${forgot ? ' Ctrl+Z starts afresh from here.' : ''}`;

/**
 * Saves one model's painting: a moment after each change (schedule), or at once (flush), by `save` (saveToBake: into
 * the bake whose GLB is `glb`; once another bake replaced that one the painting is not saved, the hub says so).
 * The session's texture is held (paint3d.js hold) while something of it is still to save, so a model the viewer lets
 * go of meanwhile is saved whole, never read once freed. Exported for the tests.
 */
export function createSaver({ project, propId, glb, session, save = saveToBake, current = reader(save) }) {
  const ref = projectRef(project);     // (the project may be renamed before the painting is saved)
  let timer = 0;
  let saves = Promise.resolve();   // the saves asked for, one after another ...
  let due = 0;                     // ... and how many of them are not done
  let gaveUp = false;
  let why = '';                    // why the last save failed, until one is through
  let changes = 0;
  let release = null;
  const dirty = () => !gaveUp && session.unsaved().length > 0;

  /**
   * The layer's map as its file holds it now goes under what is not saved yet: asked before the first save, after one
   * that was never answered and when the hub says another window was faster. Throws when it can't be read.
   * `quiet`: who asked tells the artist what came in. -> paint3d.js takeIn's counts.
   */
  async function takeIn(layer, quiet = false) {
    await renameDone();
    const theirs = await current({ project: ref.id, propId, glb }, PAINTED_LAYERS[layer].file);
    if (theirs.data.length !== session.size * session.size * 4) throw new Error('it has another size');
    const mine = session.unsaved().includes(layer);
    const took = await session.takeIn(layer, theirs);
    if (took.theirs && !quiet) toast(takenIn(took), 'info', 9000);
    // Nothing of this page is left to save (the file has it already): no answer to a save brings the prop as it is now.
    if (!took.mine && (mine || took.theirs) && projectId() === ref.id) reloadProject().catch((e) => console.warn(e));
    return took;
  }

  async function saveLayer(layer) {
    for (let turn = 1; ; turn++) {
      if (current && session.known[layer] === undefined) {
        await takeIn(layer).catch((e) => {
          throw e instanceof ApiError || e?.lost ? e : new Error(UNREADABLE(e?.message || e));
        });
        if (!session.unsaved().includes(layer)) return;
      }
      const image = await session.readAll(layer);
      await renameDone();
      try {
        const prop = await save({ project: ref.id, propId, glb }, image);
        session.savedAs(image);
        if (prop && projectId() === ref.id) replaceProp(prop);
        return;
      } catch (e) {
        if (!current || e?.code !== ELSEWHERE) {
          // (no answer, or the hub broke off: the painting may be in the file all the same)
          if (!(e instanceof ApiError) || !e.status || e.status >= 500) session.sentBlind(image);
          throw e;
        }
        session.known[layer] = undefined;
        if (turn >= TURNS) throw new Error(KEEPS_CHANGING);
      }
    }
  }

  async function saveNow() {
    if (dirty()) {
      const before = changes;
      const running = (async () => {
        try {
          for (const layer of session.unsaved()) await saveLayer(layer);
          why = '';
        } catch (e) {
          console.warn(e);
          why = e?.message || String(e);
          // The texture went with the graphics card (paint3d.js): nothing of it is sent or tried again - the model
          // shows the painting saved last once the card is back, and the painter told the artist.
          if (e?.lost) return;
          if (e instanceof ApiError && (e.status === 404 || e.status === 409 || e.status === 422)) gaveUp = changes === before;
          else waiting.add(flush);   // tried again with the next change, or when the page closes
          toast(why, 'error');
        }
      })();
      saving.add(running);
      try {
        await running;
      } finally {
        saving.delete(running);
      }
    }
    letGo();
  }

  /** Saved, given up or lost, and no change since: nothing of the texture is needed any more. */
  function letGo() {
    if (due !== 1 || waiting.has(flush)) return;
    release?.();
    release = null;
  }

  /** Saves what changed until now, after the save on its way if there is one -> once it is in the files (or failed). */
  function flush() {
    clearTimeout(timer);
    timer = 0;
    waiting.delete(flush);
    due++;
    saves = saves.then(saveNow).finally(() => { due--; });
    return saves;
  }

  return {
    schedule() {
      changes++;
      gaveUp = false;   // a new change is worth a try: what refused the last one may be over
      clearTimeout(timer);
      waiting.add(flush);
      release ||= session.hold();
      timer = setTimeout(flush, SAVE_DELAY);
    },
    flush,
    /** After the save on its way, the layer's map as its file holds it now goes under what is not saved yet: takeIn. */
    refresh(layer, quiet = false) {
      due++;
      release ||= session.hold();
      const turn = saves.then(() => takeIn(layer, quiet));
      saves = turn.catch(() => {}).finally(() => {
        letGo();
        due--;
      });
      return turn;
    },
    get busy() { return due > 0 || !!timer; },
    /** Why the last save failed ('': it did not). */
    get why() { return why; },
  };
}

/**
 * The tools of one view that shows a model to paint (options: see the top of this file): {el (the one node for the
 * viewport), bind({viewer, project, propId, glb, select(view), begin?}) (resolves once the model's painter is there, or it
 * cannot be painted), unbind(), session(make), painting(), pick(tool), pending(), flush(), painted(), destroy()}.
 * select: moves the model to a map view on the artist's behalf (the map bar's select, `byArtist`).
 */
export function createPaintBar(options = {}) {
  const {
    save = saveToBake, patches = false, overlay = null, foot = null, busy = () => false, undo = null,
    changed: onChange = null, current = reader(save), shown = null,
  } = options;
  let viewer = null;        // the viewer while a model is shown and can be painted
  let painter = null;       // paint3d.js's painter on it
  let binding = null;       // {ref (the project: renames.js), propId, glb, select}
  let token = 0;
  let sizing = null;        // {x, start} while Shift is held over the model
  let pointer = null;       // the pointer over the model (client px), for the drawn ring and the clone's mark
  let cursorSize = 0;
  let overlayUp = false;    // the stage's own tool is up (as up() / down() told the stage)
  const due = new Set();    // the savers of the models this view painted with something on its way (flush waits)

  // ---- the glass: the brush size, P and F ----------------------------------------------------------------
  const size = h('input', {
    type: 'range', class: 'range pt-size', min: 0, max: 1000, value: sizeToPos(brush.size),
    title: 'Brush size (or hold Shift and move sideways over the model)', 'aria-label': 'Brush size',
  });
  const showSize = () => {
    size.value = sizeToPos(brush.size);
    size.style.setProperty('--fill', `${size.value / 10}%`);
    size.setAttribute('aria-valuetext', `${brush.size} pixels`);
    setCursor();
  };
  size.addEventListener('input', () => {
    brush.size = posToSize(+size.value);
    showSize();
  });
  size.addEventListener('pointerup', () => size.blur());   // Shift and Ctrl+Z belong to the viewer again

  const flag = (key, label, title) => {
    const b = h('button', {
      type: 'button', class: 'pt-flag', title, 'aria-label': title.split(':')[0], 'aria-pressed': String(brush[key]),
    }, label);
    b.addEventListener('click', () => {
      brush[key] = !brush[key];
      b.setAttribute('aria-pressed', String(brush[key]));
      b.blur();
    });
    return b;
  };
  const bySize = flag('bySize', 'P', 'Pressure: a pen’s pressure sizes the brush: a light touch paints thin. A mouse always '
    + 'paints at the full size.');
  const byFade = flag('byFade', 'F', 'Fade: a pen’s pressure sets how strongly the paint covers: a light touch paints faintly. '
    + 'With Pressure too, both follow the pen.');
  const status = h('span', { class: 'pt-status', hidden: true }, 'Saving…');
  const bar = h('div', { class: 'pt-bar' }, status, size, bySize, byFade);

  // ---- the tools' column, from the top down: Orbit, the clone stamp, the marker, the stage's own ---------------
  const orbit = h('button', {
    type: 'button', class: 'pt-tool', title: 'Orbit: put the brush down, so the left button turns the view again (Esc)',
    'aria-label': 'Orbit', onclick: () => pick(null),
  }, icon('orbit'));
  // The marker is the colour field itself: a click takes it up and opens the palette (the browser's own).
  const marker = h('input', {
    type: 'color', class: 'pt-tool pt-marker', value: brush.inks.colour,
    title: 'Marker: paint on the model in any colour (a click opens the palette; Alt + click on the model picks its '
      + 'colour)', 'aria-label': 'Marker of any colour',
  });
  marker.addEventListener('click', () => pick('marker'));
  marker.addEventListener('input', () => {
    const map = target();
    brush.inks[map?.ink || 'colour'] = inkOf(map, marker.value);
    pick('marker');
  });
  marker.addEventListener('change', () => marker.blur());
  const clone = h('button', {
    type: 'button', class: 'pt-tool', title: 'Clone stamp: Ctrl+click where to copy from, then paint the copy elsewhere',
    'aria-label': 'Clone stamp', onclick: () => pick(toolUp() === 'clone' ? null : 'clone'),
  }, icon('stamp'));
  overlay?.button.addEventListener('click', () => pick(toolUp() === OVERLAY ? null : OVERLAY));
  // Left of the stage's own tool while it is up: an x that wipes what the tool painted (Ctrl+Z brings it back).
  const wipe = overlay && h('button', {
    type: 'button', class: 'pt-wipe', hidden: true, title: overlay.wipe, 'aria-label': overlay.wipe,
    onclick: () => {
      if (!busy() && !painter?.painting() && session()?.wipe(OVERLAY)) changed(OVERLAY);
    },
  }, icon('x'));
  const tools = h('div', { class: 'pt-tools' }, orbit, clone, marker,
    overlay && h('span', { class: 'pt-own' }, wipe, overlay.button), foot);

  const lines = [h('span'), h('span')];
  const hint = h('div', { class: 'pt-hint' }, ...lines);
  const ring = h('div', { class: 'pt-ring', hidden: true });
  const mark = h('div', { class: 'pt-source', hidden: true });
  const el = h('div', { class: 'pt-layer', hidden: true }, ring, mark,
    h('div', { class: 'pt-dock' }, tools, h('div', { class: 'pt-row' }, hint, bar)));

  /** The tool up here: the brush's, unless it is a stage's own this bar does not have, or the model is not begun. */
  const toolUp = () => (painter && !binding?.begin && (brush.tool !== OVERLAY || overlay) ? brush.tool : null);
  /** What the marker and the clone stamp paint in the view on screen (paintedMap), or null. */
  const target = () => (viewer ? paintedMap(viewer.view) : null);
  /** The tool up has nothing to paint in this view. */
  const unpaintable = () => !!toolUp() && toolUp() !== OVERLAY && !target();
  /** The marker's colour in the ink of the map painted. */
  const markerColour = () => brush.inks[target()?.ink || 'colour'];

  /** The stage makes the model bound paintable (its `begin`); it binds it anew then, and the tool asked for is up. */
  async function begin() {
    const mine = binding;
    if (mine.beginning) return;
    mine.beginning = true;
    try {
      await mine.begin();
    } catch (e) {
      console.warn(e);
      toast(e?.message || String(e), 'error');
      if (binding === mine) brush.tool = null;
    } finally {
      mine.beginning = false;
      if (binding === mine) sync();
    }
  }

  function pick(tool) {
    if (tool && busy()) return;
    brush.tool = tool;
    if (tool && painter && !painter.paintable()) brush.tool = null;
    if (brush.tool && binding?.begin) begin();
    // From the lit view the tool goes to the base colour's own, where the paint shows as it is, without the lights;
    // any other view is the artist's choice and stays.
    if (tool && viewer?.view === 'all') binding?.select?.('basecolor');
    sync();
  }

  function sync() {
    el.hidden = !painter;
    const tool = toolUp();
    orbit.classList.toggle('on', !tool);
    marker.classList.toggle('on', tool === 'marker');
    clone.classList.toggle('on', tool === 'clone');
    overlay?.button.classList.toggle('on', tool === OVERLAY);
    orbit.setAttribute('aria-pressed', String(!tool));
    clone.setAttribute('aria-pressed', String(tool === 'clone'));
    overlay?.button.setAttribute('aria-pressed', String(tool === OVERLAY));
    const map = target();
    const how = tool === 'marker' ? HINTS.marker : painter?.hasSource() ? HINTS.clone : HINTS.clonePick;
    const words = !tool ? NAV : tool === OVERLAY ? [overlay.hint, KEYS]
      : !map ? [NO_MAP, KEYS] : [how(map, VIEW_LABELS[map.name]), KEYS];
    lines.forEach((line, i) => { line.textContent = words[i] || ''; });
    marker.value = markerColour();
    hint.classList.toggle('active', !!tool);
    if (viewer) viewer.holdLight = !!tool;   // a light circling the model while it is painted only distracts
    if (overlay && overlayUp !== (tool === OVERLAY)) {
      overlayUp = tool === OVERLAY;
      (overlayUp ? overlay.up : overlay.down)?.();
    }
    syncWipe();
    cursorSize = 0;
    setCursor();
    place();
    shown?.();
  }

  /** The x shows while the stage's own tool is up, and can be pressed once that tool painted something. */
  function syncWipe() {
    if (!wipe) return;
    wipe.hidden = toolUp() !== OVERLAY;
    wipe.disabled = !session()?.painted(OVERLAY);
  }

  // ---- the cursor: a ring of the brush's size, the clone stamp's source mark --------------------------------
  function setCursor() {
    const canvas = viewer?.renderer?.domElement;
    if (!canvas) return;
    if (!toolUp() || unpaintable()) {
      canvas.style.cursor = toolUp() ? 'not-allowed' : '';
      ring.hidden = true;
      return;
    }
    const d = Math.max(6, Math.round(brush.size));
    if (d === cursorSize) return;
    cursorSize = d;
    canvas.style.cursor = d <= MAX_CURSOR ? ringCursor(d) : 'crosshair';
    ring.style.setProperty('--d', `${d}px`);
    place();
  }

  /** The drawn ring (a brush too big for a cursor) and the clone's source mark follow the pointer. */
  function place() {
    const box = ring.parentElement?.getBoundingClientRect();
    const tool = toolUp();
    const show = !!(tool && pointer && box && !unpaintable());
    ring.hidden = !show || cursorSize <= MAX_CURSOR;
    const source = show && tool === 'clone' ? painter.sourceAt(pointer.x, pointer.y) : null;
    mark.hidden = !source;
    if (!show) return;
    ring.style.transform = `translate(${pointer.x - box.left}px, ${pointer.y - box.top}px)`;
    if (source) mark.style.transform = `translate(${source.x - box.left}px, ${source.y - box.top}px)`;
  }

  // ---- the pointer over the model: sizing with Shift, the ring, the mark ------------------------------------
  function onMove(e) {
    if (!painter) return;
    pointer = { x: e.clientX, y: e.clientY };
    if (e.shiftKey && !e.buttons && toolUp() && !painter.painting()) {
      sizing ||= { x: e.clientX, start: brush.size };
      brush.size = dragSize(sizing.start, e.clientX - sizing.x);
      showSize();
    } else {
      sizing = null;
    }
    place();
  }
  const onLeave = () => {
    pointer = null;
    sizing = null;
    place();
  };

  // ---- keys: Esc puts the brush down, Ctrl+Z / Ctrl+Y take strokes back and bring them back ------------------
  const session = (make = false) => painter?.session(make) || null;
  const dropUndo = undoList(() => session()?.history.newest?.at);
  function onKey(e) {
    if (e.key === 'Shift') {
      if (e.type === 'keyup') sizing = null;
      return;
    }
    if (e.type !== 'keydown' || !painter || dialogOpen() || isTextField()) return;
    if (e.key === 'Escape' && brush.tool && binding?.begin) {     // asked for, not up yet (begin): not wanted any more
      brush.tool = null;
      e.preventDefault();
      return;
    }
    if (e.key === 'Escape' && toolUp() && !painter.painting()) {
      pick(null);
      e.preventDefault();
      return;
    }
    const which = isUndoKey(e) ? 'undo' : undoKey(e) === 'redo' ? 'redo' : null;
    if (!which || painter.painting() || busy()) return;
    const s = session();
    const step = which === 'undo' ? s?.history.newest : s?.history.nextRedo;
    const stroke = !!step && (which === 'redo' || isNewest(step.at));
    if (!stroke && !undo?.(which)) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    if (!stroke || !s[which]()) return;
    if (which === 'redo') step.at = undoStamp();       // made again: the newest change
    changed(step.layer || BASE);
  }
  document.addEventListener('keydown', onKey, true);
  document.addEventListener('keyup', onKey, true);

  const saverOf = (s) => s && savers.get(s);
  function saverFor(s) {
    if (!savers.has(s)) {
      savers.set(s, createSaver({
        project: binding.ref.id, propId: binding.propId, glb: binding.glb, session: s, save, current,
      }));
    }
    return savers.get(s);
  }
  function changed(layer) {
    const s = session();
    if (layer !== OVERLAY && s && binding) {
      saverFor(s).schedule();
      due.add(savers.get(s));
      status.hidden = false;
      watchSave();
    }
    syncWipe();
    onChange?.(layer);
  }

  const pending = () => [...due].some((saver) => saver.busy);
  /** Saves what is not saved yet of every model this view painted, now -> once it is in the files (or failed). */
  async function flush() {
    await Promise.all([...due].map((saver) => saver.flush()));
    for (const saver of due) if (!saver.busy) due.delete(saver);
  }

  // The "Saving…" note stays while a save is waiting or under way.
  let watching = 0;
  function watchSave() {
    clearInterval(watching);
    watching = setInterval(() => {
      if (pending()) return;
      status.hidden = true;
      clearInterval(watching);
    }, 250);
  }

  // ---- binding to a model -----------------------------------------------------------------------------------
  async function bind(next) {
    if (binding && next && binding.glb === next.glb && binding.propId === next.propId && viewer === next.viewer) return;
    unbind();
    if (!next?.viewer) return;
    const mine = token;          // a later bind() or unbind() moves it on
    const ref = projectRef(next.project);
    const { createPainter } = await import('../paint3d.js');
    if (mine !== token) return;
    viewer = next.viewer;
    binding = { ref, propId: next.propId, glb: next.glb, select: next.select, begin: next.begin };
    painter = createPainter(viewer, {
      patches,
      tool: () => (busy() ? null : toolUp()),
      target,
      refused: (why) => (why ? toast(why, 'warn') : beckon(hint)),
      viewChanged: () => sync(),
      size: () => brush.size,
      colour: () => (toolUp() === OVERLAY ? overlay.colour : markerColour()),
      bySize: () => brush.bySize,
      byFade: () => brush.byFade,
      pressure: (e) => pressure.read(e),
      strokeStart: () => pressure.start(),
      strokeEnd: () => pressure.end(),
      changed,
      source: () => sync(),
      picked: (hex) => {
        const map = target();
        if (map) brush.inks[map.ink] = pickedOn(map, hex);
        marker.value = markerColour();
      },
      lost: () => toast(overlay?.lost ? `${LOST} ${overlay.lost}` : LOST, 'error'),
      restored: () => {
        toast(RESTORED, 'info');
        if (overlay) onChange?.(OVERLAY);
      },
    });
    if (!painter.paintable()) {
      const why = painter.why;
      unbind();
      if (why) console.info('Painting is off for this model:', why);
      return;
    }
    painters.add(painter);
    const canvas = viewer.renderer.domElement;
    canvas.addEventListener('pointermove', onMove);
    canvas.addEventListener('pointerleave', onLeave);
    sync();
    const saver = saverOf(session());
    if (saver?.busy) {                   // back on a model whose painting is still on its way
      due.add(saver);
      status.hidden = false;
      watchSave();
    }
  }

  /** Lets go of the model: its painting is saved now (the save goes on after the view is gone). */
  function unbind() {
    token++;
    saverOf(session())?.flush();
    if (painter) {
      painters.delete(painter);
      painter.dropSource();
      painter.detach();
      const canvas = viewer.renderer.domElement;
      canvas.removeEventListener('pointermove', onMove);
      canvas.removeEventListener('pointerleave', onLeave);
      canvas.style.cursor = '';
      viewer.holdLight = false;
    }
    painter = null;
    viewer = null;
    binding = null;
    pointer = null;
    sync();
  }

  showSize();
  return {
    el,
    bind,
    unbind,
    /** The painting of the model on screen (paint3d.js), made now with `make`; null while there is none. */
    session,
    /** The map the view on screen paints (paintstroke.js paintedMap's); null: no model to paint, or a view of none. */
    target,
    /** Why the model on screen has no session to paint (paint3d.js), in words. */
    why: () => painter?.why || '',
    /** createSaver's refresh, for the model on screen. */
    refresh: (layer, quiet) => saverFor(session(true)).refresh(layer, quiet),
    /** The map of the layer `layer` of the model on screen as its file holds it now -> {data: RGBA8, version}. */
    async filed(layer) {
      const { ref, propId, glb } = binding;
      await renameDone();
      return current({ project: ref.id, propId, glb }, PAINTED_LAYERS[layer].file);
    },
    /** `layer` of the model on screen was changed by something else than a brush: it is saved, as after a stroke. */
    changed,
    /** A stroke is under way. */
    painting: () => !!painter?.painting(),
    /** Takes up a tool ('marker', 'clone' or 'overlay': the stage's own) or puts the brush down (null). */
    pick,
    /** A stroke, undo or redo of this prop's models has not reached their files yet, or is on its way. */
    pending,
    /** Saves what is not saved yet, now -> once it is in the files (or failed: the toast says so). */
    flush,
    /** The model on screen has strokes on a saved map from this visit (its undo history). */
    painted: () => SAVED.some((layer) => session()?.painted(layer)),
    /** ... and strokes that are not in its files: on their way, or refused by the hub. */
    unsaved: () => !!session()?.unsaved().length,
    /** ... and why, when their last save failed ('': it did not). */
    unsavedWhy: () => saverOf(session())?.why || '',
    destroy() {
      unbind();
      dropUndo();
      clearInterval(watching);
      document.removeEventListener('keydown', onKey, true);
      document.removeEventListener('keyup', onKey, true);
    },
  };
}
