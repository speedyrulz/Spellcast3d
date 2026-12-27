// "Looks fine": the artist has looked at a doubtful result (modeldoubt.js, bakedoubt.js) and finds it good. The prop
// keeps, per stage, each doubt ticked off with a stamp of the result it was about (prop.looks_fine = {stage: {id: of}},
// hub: projects.py patch_prop), so a doubt counts again when its result is another one or nobody ticked it. The hub also
// drops a stage's ticks as a new result arrives (apply_stage_patch): the name of a file does not tell. The button is in
// looksfineline.js.

/** A short stamp of what a doubt is about (a result's file and numbers): FNV-1a of their JSON. */
export function stamp(...parts) {
  let hash = 0x811c9dc5;
  for (const c of JSON.stringify(parts)) hash = Math.imul(hash ^ c.charCodeAt(0), 0x01000193) >>> 0;
  return hash.toString(16).padStart(8, '0');
}

/** Whether every one of `doubts` ([{id, of}], the prop's doubts of `stage` now) was ticked off as it is. */
export const tickedOff = (prop, stage, doubts) => doubts.length > 0
  && doubts.every(({ id, of }) => prop.looks_fine?.[stage]?.[id] === of);
