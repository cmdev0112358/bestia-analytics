// The static packager pins the index to the matching application shell.
const indexId = "e2409efe8960f3d0465a514b4ed7237b6086c4ab9f4107d27ee7ae42b6ab3dfd";
const scope = new URL("./", import.meta.url);
const prefix = "bestia-data-" + encodeURIComponent(scope.pathname) + "-";
const cacheName = prefix + indexId;
const previousId = "79dc5b7c89d1e9eff531a6519ceeae978defa1cf06f0f983470c0edfac1bd83a";
const previousName = prefix + previousId;
const partURL = hash => new URL(`./data/${hash}.bin`, import.meta.url).href;
let current;
let metadata;

export class IncompatibleData extends Error {}

// Fetch integrity works on LAN HTTP even when Web Crypto is unavailable.
const webCrypto = window.isSecureContext && Boolean(window.crypto?.subtle);
function integrity(hash) {
  const bytes = hash.match(/../g).map(pair => parseInt(pair, 16));
  return "sha256-" + btoa(String.fromCharCode(...bytes));
}

async function digest(bytes) {
  const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
  return Array.from(hash, byte => byte.toString(16).padStart(2, "0")).join("");
}

async function fetchVerified(url, hash, cache, signal) {
  const response = await fetch(url, {cache, signal, integrity: webCrypto ? "" : integrity(hash)});
  if (!response.ok) throw new Error("Missing data");
  const bytes = await response.arrayBuffer();
  if (webCrypto && await digest(bytes) !== hash) throw new IncompatibleData();
  return bytes;
}

export async function catalogue() {
  if (metadata) return metadata;
  const bytes = await fetchVerified("./data/index.json", indexId, "no-cache");
  const index = JSON.parse(new TextDecoder().decode(bytes));
  if (index.schema !== 2 || Object.keys(index.parts).length !== 360) throw new IncompatibleData();
  metadata = index;
  return index;
}

async function cachedBytes(cache, [hash, size]) {
  const cached = await cache?.match(partURL(hash));
  if (!cached) return null;
  const bytes = await cached.arrayBuffer();
  return bytes.byteLength === size && await digest(bytes) === hash ? bytes : null;
}

async function verified(part, cache, signal, previous) {
  const [hash, size] = part;
  const url = partURL(hash);
  const saved = await cachedBytes(cache, part);
  if (saved) return saved;
  // Only identical bytes are reusable, even when the previous cache is complete.
  let bytes = await cachedBytes(previous, part);
  if (!bytes) {
    bytes = await fetchVerified(url, hash, "reload", signal);
    if (bytes.byteLength !== size) throw new IncompatibleData();
  }
  if (cache) {
    try { await cache.put(url, new Response(bytes)); }
    catch (error) { if (signal) throw error; }
  }
  return bytes;
}

export async function load(key) {
  if (current?.key === key) return current;
  const index = await catalogue();
  const cache = webCrypto ? await window.caches?.open(cacheName).catch(() => null) : null;
  const bytes = await verified(index.parts[key], cache);
  const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
  const records = await new Response(stream).json();
  current = {key, records};
  return current;
}

export async function availability() {
  const index = await catalogue();
  const cache = await caches.open(cacheName);
  const parts = Object.values(index.parts);
  const missing = [];
  for (const part of parts) {
    if (!await cachedBytes(cache, part)) missing.push(part);
  }
  return {
    migration: await caches.has(previousName),
    saved: parts.length - missing.length, total: parts.length,
    remaining: missing.reduce((total, [, size]) => total + size, 0),
  };
}

export async function download(signal, progress) {
  const index = await catalogue();
  const cache = await caches.open(cacheName);
  const parts = Object.values(index.parts);
  const previous = await caches.has(previousName) ? await caches.open(previousName) : null;
  let completed = 0;
  // Bound memory use and keep only complete, verified partitions on cancellation.
  for (const part of parts) {
    signal.throwIfAborted();
    await verified(part, cache, signal, previous);
    progress(++completed, parts.length);
  }
  signal.throwIfAborted();
  if (previous) {
    // Re-read the complete new cache before releasing the known v1.1 backup.
    const {saved, total} = await availability();
    if (saved !== total) throw new IncompatibleData();
    signal.throwIfAborted();
    await caches.delete(previousName);
    const shellPrefix = "bestia-shell-" + encodeURIComponent(scope.href) + "-";
    for (const name of await caches.keys()) {
      if (!name.startsWith(shellPrefix)) continue;
      const response = await (await caches.open(name)).match(new URL("data/index.json", scope));
      if (response && await digest(await response.arrayBuffer()) === previousId) await caches.delete(name);
    }
  }
}
