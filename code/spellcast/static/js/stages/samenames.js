// Props that share a name. The hub numbers their export folders by their order (exports.file_stems: Crate, Crate_2), so
// renaming or deleting the first gives its folder to the second. A prop that gets a name another has is numbered at
// once (propcopy.name_of_its_own), and the page says so (nameTaken); projects from before keep theirs, and the Export
// page's check names them (sharedNames).

const MAX_FOLDER = 60;      // projects.MAX_PROJECT_NAME
const RESERVED = /^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])$/i;

/** What the artist is told when the hub gave a prop called `wanted` the name `got`; '' when it has the one wanted. */
export const nameTaken = (wanted, got) => (!wanted || !got || wanted === got ? ''
  : `Another prop already has the export folder of “${wanted}”, so this prop is now called “${got}”.`);

/** A prop's name as its export folder ('' when nothing is left). The same as the hub's exports.file_stem. */
export function exportFolder(name) {
  const safe = String(name ?? '').normalize('NFC').replace(/[^\p{L}\p{N}_ \-.()[\],+!']+/gu, (run, at, all) => {
    // (accents and vowel signs stay on their letter: projects._unsafe_as_space)
    const kept = /[\p{L}\p{N}_]$/u.test(all.slice(0, at)) ? run.match(/^\p{M}*/u)[0] : '';
    return kept === run ? kept : `${kept} `;
  });
  let folder = [...safe.trim().replace(/ +/g, ' ')].slice(0, MAX_FOLDER).join('').replace(/^[ .]+|[ .]+$/g, '');
  if (RESERVED.test(folder.split('.')[0].trim())) {
    folder = folder.includes('.') ? folder.replace('.', '_') : `${folder} project`;
  }
  return folder.replace(/ /g, '_').replace(/_+/g, '_').replace(/^[_.]+|[_.]+$/g, '');
}

/**
 * The props of `boxes` that share a name, as folders go (Windows takes "Crate" and "crate" for one): [{prop, folder:
 * the numbered folder it saves into, or '' for one whose folder is its name's}], in their order.
 */
export function sharedNames(boxes) {
  const same = (text) => text.toUpperCase().toLowerCase();
  const own = boxes.map((p) => exportFolder(p.name) || p.id);
  const taken = new Set();
  const folders = own.map((base) => {
    let folder = base;
    for (let n = 2; taken.has(same(folder)); n += 1) folder = `${base}_${n}`;
    taken.add(same(folder));
    return folder;
  });
  return boxes.map((prop, i) => ({ prop, folder: folders[i] === own[i] ? '' : folders[i], i }))
    .filter(({ folder, i }) => folder || own.some((other, j) => j !== i && same(other) === same(own[i])))
    .map(({ prop, folder }) => ({ prop, folder }));
}
