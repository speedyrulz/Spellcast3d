// The hub HTTP API (see ARCHITECTURE.md "Hub HTTP API"). Every error becomes an ApiError whose
// message is the hub's user-facing "detail".

import { inProject } from './renames.js';

export class ApiError extends Error {
  constructor(status, message, code = null) {
    super(message);
    this.status = status;
    this.code = code;        // what the page acts on by itself (the hub's "code"), or null
  }
}

const OFFLINE = "Can't reach Spellcast3D. Make sure its black console window is still open, then try again.";

export function api(method, path, body) {
  const init = { method, headers: {} };
  if (body instanceof FormData) {
    init.body = body;
  } else if (body !== undefined) {
    init.headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(body);
    init.keepalive = new Blob([init.body]).size < 60000;   // lets the last autosave finish while the tab closes (the limit is in bytes)
  }
  return inProject(path, (to) => ask(to, init));
}

async function ask(path, init, heard = null) {
  let res;
  let text;
  try {
    res = await fetch(path, init);
    text = await res.text();
  } catch {
    throw new ApiError(0, OFFLINE);
  }
  const data = answer(res.status, text);
  heard?.(res.headers);
  return data;
}

/**
 * POSTs files as multipart form data: one `field` part per {file, path}, named by its path so folders
 * survive ("textures/wood.png"), after the plain text `fields` ({name: value}). onProgress(fraction | null)
 * follows the upload itself (fetch cannot); the promise settles like api() once the hub has answered.
 */
export function uploadFiles(path, files, { field = 'files', onProgress, fields = {} } = {}) {
  const form = new FormData();
  for (const [key, value] of Object.entries(fields)) form.append(key, value);
  for (const { file, path: name } of files) form.append(field, file, name);
  return inProject(path, (to) => new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', to);
    xhr.upload.onprogress = (e) => onProgress?.(e.lengthComputable ? e.loaded / e.total : null);
    xhr.onload = () => {
      try {
        resolve(answer(xhr.status, xhr.responseText));
      } catch (e) {
        reject(e);
      }
    };
    xhr.onerror = () => reject(new ApiError(0, OFFLINE));
    xhr.send(form);
  }));
}

/** PUTs raw bytes (application/octet-stream) and settles like api(); heard(headers): the answer's, once it is good. */
export function putBytes(path, bytes, heard = null) {
  return inProject(path, (to) => ask(to, {
    method: 'PUT', headers: { 'Content-Type': 'application/octet-stream' }, body: bytes,
  }, heard));
}

/** GETs a file's bytes -> {bytes, headers}; an error as api()'s. */
export function getBytes(path) {
  return inProject(path, async (to) => {
    let res;
    let bytes;
    try {
      res = await fetch(to, { cache: 'no-store' });
      bytes = new Uint8Array(await res.arrayBuffer());
    } catch {
      throw new ApiError(0, OFFLINE);
    }
    if (res.status !== 200) answer(res.status, new TextDecoder().decode(bytes));
    return { bytes, headers: res.headers };
  });
}

function answer(status, text) {
  let data = null;
  if (text) {
    try { data = JSON.parse(text); } catch { data = null; }
  }
  if (status < 200 || status >= 300) throw new ApiError(status, detailOf(data, status), data?.code || null);
  return data;
}

function detailOf(data, status) {
  const d = data?.detail;
  if (typeof d === 'string' && d) return d;
  if (Array.isArray(d) && d.length) return d.map((x) => x?.msg || String(x)).join('; ');
  return `Spellcast3D could not do that (error ${status}). The console window may show more details. Please try again.`;
}

const enc = encodeURIComponent;

export const projectApi = (project) => `/api/projects/${enc(project)}`;
export const propApi = (project, propId) => `${projectApi(project)}/props/${enc(propId)}`;

/** URL of a file inside projects/<project>/props/<propId>/ (rel as stored in project.json). */
export function fileUrl(project, propId, rel, bust) {
  if (!rel) return null;
  const path = ['props', propId, ...rel.split('/')].map(enc).join('/');
  return `/files/${enc(project)}/${path}${bust ? `?v=${bust}` : ''}`;
}

/** Tool URLs are reported as http://127.0.0.1:P/...; point them at whatever host this page uses. */
export function localUrl(url) {
  if (!url) return null;
  try {
    const u = new URL(url, location.href);
    u.hostname = location.hostname;
    return u.href;
  } catch {
    return url;
  }
}
