// Kill switch for the service worker the previous version of this app installed on this origin.
// Browsers that still have it fetch this file on their next visit; it clears the old caches,
// unregisters itself and reloads open pages so they get current code. Safe to delete once no
// browser that ran the old app is left (or when this app adds its own offline service worker).
self.addEventListener("install", () => self.skipWaiting());

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      for (const key of await caches.keys()) await caches.delete(key);
      await self.registration.unregister();
      for (const client of await self.clients.matchAll({ type: "window" })) client.navigate(client.url);
    })(),
  );
});
