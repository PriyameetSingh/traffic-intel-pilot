// The VMS gateway does not reliably negotiate gzip for binary geometry.
// These byte-for-byte gzip copies are protected by the same session check.
export async function mapAsset(url, packed = import.meta.env?.BASE_URL === '/digital-twin/') {
  if (packed && /^data\/kanpur\/(?:[\w-]+\.geojson|tiles\/(?:full|medium|coarse)\/-?\d+_-?\d+\.bin)$/.test(url)
      && typeof DecompressionStream === 'function') {
    try {
      const res = await fetch('packed/' + url + '.pack');
      if (res.status === 401 || res.status === 403) return res;
      if (res.ok) {
        const stream = res.body.pipeThrough(new DecompressionStream('gzip'));
        // Finish decoding here so truncated copies also fall back to the original.
        return new Response(await new Response(stream).blob());
      }
    } catch { /* Original asset remains available during rolling upgrades. */ }
  }
  return fetch(url);
}
