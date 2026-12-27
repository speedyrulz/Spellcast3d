// "Save this map" and "Use my edited map…", at the end of the map bar under Projection's baked low poly while it can be
// painted (paintbar.js): the map the view shows goes out as a PNG, and comes back as the artist edited it in Photoshop,
// Krita or another program. It counts as painting: one step of the painting's undo history, saved as a stroke is. The
// PNG is read here byte for byte (pngread.js): no browser turns its colours by a profile. Only an 8-bit PNG of the map's
// own size is taken; anything else is refused, with the reason.

import { h } from '../dom.js';
import { VIEW_LABELS } from '../mapbar.js';
import { decodePng, pngHeader } from '../pngread.js';
import { confirmDialog, toast } from '../ui.js';
import { stateOf } from './mapmerge.js';
import { takenIn } from './paintbar.js';

const WORDS = {
  basecolor: 'base colour', roughness: 'roughness', metallic: 'metallic', ao: 'AO', normal: 'normal', emissive: 'emissive',
};
const VIEWS = Object.keys(WORDS).map((name) => VIEW_LABELS[name]).join(', ');
const NO_MAP = `Pick the map first: ${VIEWS.replace(/, ([^,]*)$/, ' or $1')}.`;
const TURNS = 5;        // so many saves are waited for while the artist paints on
const GONE = 'another model came on the screen, or a new bake began, before it was done. Try it again on the model '
  + 'you want.';
const WHOLE = 0.9;      // of the texels the model uses: more changed, and the picture as good as replaces the map

// What a file that is no PNG is, by its first bytes.
const OTHERS = [
  ['JPG', [0xff, 0xd8, 0xff]], ['WebP', [0x52, 0x49, 0x46, 0x46]], ['TIFF', [0x49, 0x49, 0x2a]], ['TIFF', [0x4d, 0x4d, 0]],
  ['Photoshop', [0x38, 0x42, 0x50, 0x53]], ['GIF', [0x47, 0x49, 0x46]], ['BMP', [0x42, 0x4d]], ['EXR', [0x76, 0x2f, 0x31, 1]],
];

/** Why the file whose first bytes are `head` cannot be the map (`side` x `side` px), or '': asked before it is read. */
export function whyNot(head, side) {
  const png = pngHeader(head);
  if (!png) {
    const [what] = OTHERS.find(([, bytes]) => bytes.every((b, i) => head[i] === b)) || [];
    return `it is ${what ? `a ${what} file` : 'not a PNG picture'}. Save it as a PNG (8 bits a channel) and load that.`;
  }
  if (png.width !== side || png.height !== side) {
    return `it is ${png.width} x ${png.height} pixels, and this map is ${side} x ${side}. Save it at ${side} x ${side}, `
      + 'with nothing moved, and load it again.';
  }
  if (png.depth === 16) return 'it has 16 bits a channel. Save it with 8 bits a channel and load it again.';
  return '';
}

/** A picture's refusal in words (stages/mapmerge.js pictureOnto): it does not suit the map `name`. */
const REFUSED = {
  coloured: (name) => `the ${WORDS[name]} map is grey, and this picture has colours. Save it as a grey picture and load `
    + 'it again.',
  grey: () => 'this picture is grey, and a normal map never is. Is it for another map? Pick that map’s view first.',
};

/**
 * What the artist is told once the picture `file` is on the model as the map `name` (`made`: putPicture's answer;
 * `took`: what another window had painted came in first, paint3d.js takeIn's counts).
 */
export function loadedWords(file, name, made, noWayBack = false, took = null) {
  if (!made.changed) {
    return made.alpha
      ? `“${file}” changed nothing: it differs from the map on the model only where it is transparent, and a map’s `
        + 'transparency can’t be changed this way.'
      : `“${file}” is the same as the map on the model: nothing changed.`;
  }
  const theirs = ' Another window had painted on this map too: that is under your picture now'
    + `${noWayBack ? '' : ', and Ctrl+Z shows it'}.`;
  return `Your edited ${WORDS[name]} map is on the model.${noWayBack ? '' : ' Ctrl+Z takes it back.'}`
    + `${took?.theirs ? theirs : ''}`
    + `${made.turned ? ' It was made for DirectX, so its green was turned over to fit.' : ''}`
    + `${made.unsure ? ' If bumps look like dents, turn over the picture’s green channel and load it again.' : ''}`
    + `${made.usedChanged > WHOLE * made.used ? ' Almost all of it differs from the map before, so the whole map now counts '
      + 'as painted: a new bake keeps it instead of making this map anew.' : ''}`;
}

/**
 * The two buttons for the bar `paint` (createPaintBar's; its option `shown` calls sync): {el (their nodes), sync(),
 * done(): a promise for when no map is being saved or loaded, true if it waited for one}.
 * prop() -> the prop as it is now; url(path) -> the address of a file of its bake. Neither button is ever silent:
 * what it did not do, a toast says, and why.
 */
export function editedMap({ paint, prop, url }) {
  let working = false;
  // Per map's file: the states of the map (stateOf) a picture of the artist's may have come from - as "Save this map"
  // gave it out, and as each picture left it. In any other, there is painting on it the picture knows nothing of.
  const states = new Map();
  const input = h('input', { type: 'file', accept: 'image/png,.png', style: 'display:none' });
  const chip = (words, onclick) => h('button', {
    type: 'button', class: 'chip toggle map-file', hidden: true, onclick,
  }, words);
  const save = chip('Save this map', () => saveMap());
  const use = chip('Use my edited map…', () => input.click());
  input.addEventListener('change', () => {
    const [file] = input.files || [];
    if (file) load(file);
    input.value = '';       // (the same file again, saved anew meanwhile, is a change too)
  });

  const fileKey = (path) => url(path).split('?')[0];       // (without the project's stamp: it is read again at times)
  const fileOf = (name) => (prop().projection?.maps || []).find((map) => map.id === name)?.path;

  function sync() {
    const map = paint.target();
    const path = map && fileOf(map.name);
    const words = map && WORDS[map.name];
    const not = working ? 'A moment: a map is being saved or loaded.' : map ? '' : NO_MAP;
    save.hidden = use.hidden = paint.el.hidden;
    save.disabled = !!not || !path;
    use.disabled = !!not;
    const green = map?.name === 'normal' ? ' It is saved the OpenGL way (green up), whatever the bake is set to: keep it '
      + 'that way when you edit it.' : '';
    save.title = not || (path ? `Saves the ${words} map as it is now, with your painting, as a PNG picture: edit it in `
      + `Photoshop, Krita or another program.${green}` : `This bake has no ${words} map of its own to save.`);
    use.title = not || `Puts the ${words} map you edited in another program on the model, as if you had painted it (Ctrl+Z `
      + 'takes it back). Get the picture with “Save this map”, keep its size, and save it as a PNG with 8 bits a channel.';
  }

  /** Every stroke is in the files, one made meanwhile too; throws the reason when they can't be. */
  async function settled(wanted) {
    for (let turn = 1; ; turn++) {
      while (paint.painting()) await new Promise((resolve) => setTimeout(resolve, 100));
      await paint.flush();
      if (!wanted()) throw new Error(GONE);
      if (!paint.unsaved() && !paint.painting()) return;
      const why = paint.unsavedWhy();
      if (why || turn >= TURNS) {
        throw new Error(`your last strokes are not in it yet. ${why || 'Stop painting for a moment and try again.'}`);
      }
    }
  }

  /** The map's file as it is once the last strokes are in it, downloaded by the browser. */
  async function saveMap() {
    const map = paint.target();
    const path = map && fileOf(map.name);
    if (!path || working) return;
    working = true;
    sync();
    const session = paint.session();
    const { id } = prop();
    try {
      await settled(() => paint.session() === session && prop()?.id === id && fileOf(map.name) === path);
      const from = url(path);
      try {
        states.set(fileKey(path), new Set([stateOf((await paint.filed(map.layer)).data, map.channels)]));
      } catch (e) {
        console.warn(e);
        states.delete(fileKey(path));        // (not known then: a picture is loaded without the question)
      }
      h('a', { href: from, download: `${prop().name.replace(/[\\/:*?"<>|]/g, '_')}_${map.name}.png` }).click();
    } catch (e) {
      console.warn(e);
      toast(`The ${WORDS[map.name]} map was not saved as a picture: ${e?.message || e}`, 'error');
    } finally {
      working = false;
      sync();
    }
  }

  /** The picture goes on the model, once the artist agreed to what it takes away -> putPicture's answer, or null: no. */
  async function put(session, map, picture, wanted, known) {
    const how = { wanted, known, noWayBack: false };
    for (;;) {
      const made = await session.putPicture(map, picture, how);
      if (made.painted) {
        const yes = await confirmDialog({
          title: 'This map was painted on since', ok: 'Load it anyway', danger: true,
          message: `The ${WORDS[map.name]} map was painted on after “Save this map”, here or in another window. Your `
            + 'picture does not have that painting, and would replace it.',
        });
        if (!yes) return null;
        how.known = null;
      } else if (made.noRoom) {
        const three = map.layer === 'orm' ? ' Your strokes on roughness, metallic and AO go together: none of them could '
          + 'be taken back any more.' : '';
        const yes = await confirmDialog({
          title: 'Load it without a way back?', ok: 'Load it', danger: true,
          message: `This computer has not enough free memory to keep the ${WORDS[map.name]} map as it is now for Ctrl+Z. `
            + 'Loaded all the same, your picture can’t be taken back, nor can your earlier strokes on this map.'
            + `${three} “Save this map” first gives you a copy.`,
        });
        if (!yes) return null;
        how.noWayBack = true;
      } else {
        return { ...made, noWayBack: how.noWayBack };
      }
    }
  }

  async function load(file) {
    if (working) return;            // (the button is off, and says why)
    const map = paint.target();
    const session = map && paint.session(true);
    if (!session) {
      toast(`“${file.name}” was not loaded: ${map ? paint.why() || GONE : NO_MAP}`, 'error');
      return;
    }
    working = true;
    sync();
    const wanted = () => paint.session() === session;     // the same model still on screen, and to be painted
    const known = states.get(fileKey(fileOf(map.name) || map.name));
    let took = null;                                      // what another window had painted, until the artist is told
    try {
      const why = whyNot(new Uint8Array(await file.slice(0, 64).arrayBuffer()), session.size) || session.useLayer(map);
      if (why) throw new Error(why);
      const { data } = await decodePng(new Uint8Array(await file.arrayBuffer()));
      if (!wanted()) throw new Error(GONE);
      const came = await paint.refresh(map.layer, true);  // (it is under the picture then, and in its undo step)
      if (came.theirs) took = came;
      if (!wanted()) throw new Error(GONE);
      const made = await put(session, map, data, wanted, known || null);
      if (!made) return;
      if (made.gone) throw new Error(GONE);
      if (made.refused) throw new Error(REFUSED[made.refused](map.name));
      if (made.changed) {
        paint.changed(map.layer);
        known?.add(made.state);
      }
      toast(loadedWords(file.name, map.name, made, made.noWayBack, took), made.changed ? 'success' : 'info', 9000);
      if (made.changed) took = null;
    } catch (e) {
      console.warn(e);
      toast(`“${file.name}” was not loaded: ${wanted() ? e?.message || e : GONE}`, 'error');
    } finally {
      if (took) toast(takenIn(took), 'info', 9000);
      working = false;
      sync();
    }
  }

  async function done() {
    const waited = working;
    while (working) await new Promise((resolve) => setTimeout(resolve, 50));
    return waited;
  }

  sync();
  return { el: [save, use, input], sync, load, done };
}
