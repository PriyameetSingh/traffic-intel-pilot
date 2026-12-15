import { randomBytes } from 'node:crypto';
import { mkdir, rename, rm, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { validateCrossingGeometry } from '../../src/controllers/CrossingGeometry.js';

const ENDPOINT_PATTERN = /^\/api\/traffic\/([^/?#]+)\/crossing(?:\?(.+))?$/;
const SITES = new Set(['iitk-gate', 'allenganj']);
const MAX_BODY_BYTES = 64 * 1024;
const MAX_ENCODED_VIEW_LENGTH = 2048;
const SOURCE_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const LOOPBACK = new Set(['127.0.0.1', '::1', '::ffff:127.0.0.1', '0:0:0:0:0:0:0:1']);

function respond(res, status, payload) {
  if (res.headersSent || res.writableEnded) return;
  res.statusCode = status;
  res.setHeader('Content-Type', 'application/json; charset=utf-8');
  res.setHeader('Cache-Control', 'no-store');
  res.setHeader('X-Content-Type-Options', 'nosniff');
  res.end(JSON.stringify(payload));
}

function originAllowed(req) {
  const origin = req.headers.origin;
  if (origin === undefined) return true;
  if (typeof origin !== 'string' || typeof req.headers.host !== 'string') return false;
  try {
    const originUrl = new URL(origin);
    if (originUrl.protocol !== 'http:' && originUrl.protocol !== 'https:') return false;
    const requestUrl = new URL(`${req.socket.encrypted ? 'https' : 'http'}://${req.headers.host}`);
    return originUrl.origin === requestUrl.origin && originUrl.host === requestUrl.host;
  } catch {
    return false;
  }
}

function requestTarget(url) {
  const match = ENDPOINT_PATTERN.exec(url);
  if (!match || !SITES.has(match[1])) return null;
  const [, site, query] = match;
  if (query === undefined) return site === 'iitk-gate' ? { site, view: null } : { error: 'allenganj requires an exact view query' };
  const viewMatch = /^view=([^&]*)$/.exec(query);
  if (!viewMatch || !viewMatch[1] || viewMatch[1].length > MAX_ENCODED_VIEW_LENGTH) {
    return { error: 'Expected exactly one non-empty view query value' };
  }
  try {
    // Match URLSearchParams' form-query plus handling, while rejecting invalid
    // percent/UTF-8 escapes instead of silently replacing malformed sequences.
    const view = decodeURIComponent(viewMatch[1].replace(/\+/g, ' '));
    if (!view.trim()) return { error: 'view must not be blank' };
    return { site, view };
  } catch {
    return { error: 'view contains invalid percent encoding' };
  }
}

async function readJson(req, res) {
  const declaredLength = Number(req.headers['content-length']);
  if (Number.isFinite(declaredLength) && declaredLength > MAX_BODY_BYTES) {
    req.resume();
    respond(res, 413, { ok: false, errors: ['JSON body exceeds 64 KiB'] });
    return { ok: false };
  }

  const chunks = [];
  let size = 0;
  let tooLarge = false;
  for await (const chunk of req) {
    size += chunk.length;
    if (size > MAX_BODY_BYTES) {
      tooLarge = true;
    } else if (!tooLarge) {
      chunks.push(chunk);
    }
  }
  if (tooLarge) {
    respond(res, 413, { ok: false, errors: ['JSON body exceeds 64 KiB'] });
    return { ok: false };
  }
  try {
    return { ok: true, value: JSON.parse(Buffer.concat(chunks).toString('utf8')) };
  } catch (error) {
    respond(res, 400, { ok: false, errors: [`Invalid JSON: ${error.message}`] });
    return { ok: false };
  }
}

function outputPath(root, site, view) {
  if (view === null) return path.resolve(root, 'public/data/traffic/iitk-gate/crossing.json');
  // The decoded camera is never used as a path component. Encoding the entire
  // string makes slashes, dots, absolute paths, and platform separators inert.
  return path.resolve(root, 'public/data/traffic', site, 'crossings', `${encodeURIComponent(view)}.json`);
}

async function atomicStore(root, site, view, value) {
  const output = outputPath(root, site, view);
  await mkdir(path.dirname(output), { recursive: true });
  const temporary = `${output}.${process.pid}.${randomBytes(8).toString('hex')}.tmp`;
  try {
    await writeFile(temporary, `${JSON.stringify(value, null, 2)}\n`, { encoding: 'utf8', flag: 'wx' });
    await rename(temporary, output);
  } catch (error) {
    await rm(temporary, { force: true }).catch(() => {});
    throw error;
  }
}

/** Vite development-only, fixed-site persistence for operator crossing drawings. */
export function crossingDevPlugin() {
  return {
    name: 'iitk-crossing-geometry-dev-store',
    apply: 'serve',
    configureServer(server) {
      server.middlewares.use(async (req, res, next) => {
        const target = requestTarget(req.url);
        if (!target || req.method !== 'PUT') {
          next();
          return;
        }
        if (target.error) {
          respond(res, 400, { ok: false, errors: [target.error] });
          return;
        }
        if (!LOOPBACK.has(req.socket.remoteAddress) || !originAllowed(req)) {
          respond(res, 403, { ok: false, errors: ['Crossing geometry may only be written from a same-origin loopback session'] });
          return;
        }
        const contentType = String(req.headers['content-type'] ?? '').split(';', 1)[0].trim().toLowerCase();
        if (contentType !== 'application/json') {
          req.resume();
          respond(res, 415, { ok: false, errors: ['Content-Type must be application/json'] });
          return;
        }
        if (req.headers['content-encoding'] && req.headers['content-encoding'].toLowerCase() !== 'identity') {
          req.resume();
          respond(res, 415, { ok: false, errors: ['Compressed request bodies are not supported'] });
          return;
        }

        try {
          const body = await readJson(req, res);
          if (!body.ok) return;
          // JSON null is the explicit editor operation for removing only the
          // selected camera view (or the original IITK document on a no-view PUT).
          if (body.value !== null) {
            const validation = validateCrossingGeometry(body.value, { replayId: target.site });
            if (!validation.ok) {
              respond(res, 422, { ok: false, errors: validation.errors });
              return;
            }
            if (target.view !== null && body.value.camera !== target.view) {
              respond(res, 422, { ok: false, errors: ['body camera must exactly match the view query'] });
              return;
            }
          }
          const root = server.config?.root ? path.resolve(server.config.root) : SOURCE_ROOT;
          await atomicStore(root, target.site, target.view, body.value);
          respond(res, 200, { ok: true });
        } catch (error) {
          respond(res, 500, { ok: false, errors: [`Could not persist crossing geometry: ${error.message}`] });
        }
      });
    },
  };
}
