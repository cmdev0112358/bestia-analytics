// Generated release constants. A new worker waits until old clients close.
const prefix = "bestia-shell-" + encodeURIComponent(self.registration.scope) + "-";
const shell = prefix + "5542608f0bfe19497ec17032e60c9d3ce35fa2ce2f4f74def3c4ee77fe258919";
const files = {"index.html": "sha256-Rnx5ODMwHNAKYcblRigtqcIarcU6Jgambb9bT/0CHEA=", "style.css": "sha256-eTgrN4Ow4fo7Y8d1bCVK+I/APqyIlHvjEpb9YAj0QfA=", "app.js": "sha256-Gd2VNslk4P/Oii/YoftQlqPuDWRCnzajrjcMJJuuTP0=", "it.js": "sha256-uZ80jIdEw7FsXEr77rrwIi583Pd7H+hjASvBrdf1JQY=", "cards.js": "sha256-xG2mgwAPVZeLeXDwIvRMB09SbflyE5LIgLFjjVrdtlk=", "model.js": "sha256-oTsf08yrwPAApGIjXuPOlwRQgYJ3MZce1ssnXO+PkAM=", "metrics.js": "sha256-9pgVhyfNhSnBuf8EZ0xkKbTCvCbDMs0I+RV7aHn6VIA=", "store.js": "sha256-v0624PnV5X7y3hYcenBcwsfMwO86cUxRmPZ9sUF5sbQ=", "report.js": "sha256-Va8U30eeCf1zPyEHj4erxZxR2WBZLe31drXfA8rYcJI=", "manifest.webmanifest": "sha256-HYMlFjGOpUiMyz9bqYexLM9VO5ksyiVmV8GYJ2Y5zuk=", "icon.svg": "sha256-POk7pLl4HxQPqrEmgaeD/salvMJGF2QRbKqF8AanKhE=", "192.png": "sha256-hyL+CNDgB+Rhd4jp0K7gw70wbyDW8U2wgmnXdc7H50M=", "512.png": "sha256-nJaoETP/hF71+fcS+XlzjwidSVjv7WBWiixoS9TRC5s=", "data/index.json": "sha256-4kCe/olg89BGWlFLTtcje2CGxKufQQfSfueuQrarPf0="};
const urls = new Map(Object.entries(files).map(([path, integrity]) =>
  [new URL(path, self.registration.scope).href, integrity]));
const asset = url => new Request(url, {cache: "reload", integrity: urls.get(url)});

self.addEventListener("install", event => {
  event.waitUntil((async () => {
    const cache = await caches.open(shell);
    await cache.addAll([...urls.keys()].map(asset));
  })());
});

self.addEventListener("activate", event => {
  event.waitUntil((async () => {
    // Keep previous data and its index until store.js verifies the migration.
    const index = new URL("data/index.json", self.registration.scope).href;
    const active = await (await caches.open(shell)).match(index);
    const contents = await active.text();
    for (const name of await caches.keys()) {
      if (!name.startsWith(prefix) || name === shell) continue;
      const previous = await (await caches.open(name)).match(index);
      if (previous && await previous.text() === contents) await caches.delete(name);
    }
    await self.clients.claim();
  })());
});

self.addEventListener("fetch", event => {
  if (event.request.method !== "GET") return;
  const url = new URL(event.request.url);
  url.search = "";
  const target = url.href === self.registration.scope
    ? new URL("index.html", url).href : url.href;
  // Partition reads and integrity checks belong to store.js.
  if (urls.has(target)) {
    event.respondWith(caches.open(shell).then(async cache =>
      (await cache.match(target)) ?? fetch(asset(target))));
  }
});
