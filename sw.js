/* Shah Family Wealth Dashboard — service worker.
   Strategy is deliberately NOT "cache forever": holdings data in this app
   changes multiple times a day, so the app shell itself uses network-first
   (always try for the freshest version, only fall back to what's cached
   when there's genuinely no connection). The external CDN dependencies
   (React/ReactDOM at pinned versions, Google Fonts) rarely change, so
   those use cache-first for speed.
*/
const CACHE_NAME = "shah-wealth-v4"; // bumped: v1 could serve stale entries cached before the no-store fix below
const APP_SHELL_URL = self.registration.scope; // the deployed index.html itself

const CDN_HOSTS = ["unpkg.com", "fonts.googleapis.com", "fonts.gstatic.com"];

self.addEventListener("install", function(event) {
  self.skipWaiting();
});

self.addEventListener("activate", function(event) {
  event.waitUntil(
    caches.keys().then(function(names){
      return Promise.all(
        names.filter(function(n){ return n !== CACHE_NAME; })
             .map(function(n){ return caches.delete(n); })
      );
    }).then(function(){ return self.clients.claim(); })
  );
});

/* ── Web Push: receive and display incoming notifications ── */
self.addEventListener("push", function(event) {
  var data = {};
  try { data = event.data ? event.data.json() : {}; } catch(e) {}
  var title = data.title || "Shah Family Dashboard";
  var options = {
    body: data.body || "",
    icon: "icon-192.png",
    badge: "icon-192.png",
    tag: data.tag || undefined, // same tag replaces a still-pending notification rather than stacking
    data: { url: data.url || self.registration.scope },
  };
  event.waitUntil(self.registration.showNotification(title, options));
});

self.addEventListener("notificationclick", function(event) {
  event.notification.close();
  var targetUrl = (event.notification.data && event.notification.data.url) || self.registration.scope;
  event.waitUntil(
    clients.matchAll({ type: "window", includeUncontrolled: true }).then(function(windowClients){
      for (var i = 0; i < windowClients.length; i++) {
        var client = windowClients[i];
        if (client.url.indexOf(self.registration.scope) === 0 && "focus" in client) {
          return client.focus();
        }
      }
      if (clients.openWindow) return clients.openWindow(targetUrl);
    })
  );
});

self.addEventListener("fetch", function(event) {
  var url = new URL(event.request.url);
  if (event.request.method !== "GET") return; // never intercept non-GET

  /* app.js is versioned by content hash (?v=...) and vendor/ is pinned, so both are safe to serve cache-first */
  var isCdn = CDN_HOSTS.indexOf(url.hostname) !== -1 || (url.origin === self.location.origin && (/\/vendor\//.test(url.pathname) || (/\/app\.js$/.test(url.pathname) && url.search.indexOf("v=") !== -1)));

  if (isCdn) {
    // Cache-first: these are pinned versions, unlikely to change, and
    // serving from cache immediately makes repeat loads much faster.
    event.respondWith(
      caches.match(event.request).then(function(cached){
        if (cached) return cached;
        return fetch(event.request).then(function(res){
          var copy = res.clone();
          caches.open(CACHE_NAME).then(function(c){ c.put(event.request, copy); });
          return res;
        });
      })
    );
    return;
  }

  // Stale-while-revalidate for the app shell: show the cached copy
  // instantly (the page is ~2.8MB, so waiting on the network every launch
  // is the biggest cost), and in the background fetch the latest with
  // cache:"no-store". If the latest differs from what was just served, tell
  // the open pages so they show the "Update available / Reload" banner.
  // First visit (nothing cached) or cache miss falls straight to the network.
  event.respondWith(
    caches.match(event.request).then(function(cached){
      var bg = Promise.resolve();
      /* clone now: once `cached` is handed to the page its body is used up */
      var cachedCopy = cached ? cached.clone() : null;
      var network = fetch(event.request, {cache: "no-store"}).then(function(res){
        if (res && res.ok) {
          var copy = res.clone();
          /* Decide "is there an update?" by comparing the actual page text, not
             ETag / Last-Modified / Content-Length: the CDN returns different
             header values for identical content (and encoded vs decoded sizes),
             which made the "Update available" banner appear when nothing changed. */
          var changedP = Promise.resolve(false);
          if (cachedCopy && event.request.mode === "navigate" && !/capital-gains\.html$/.test(url.pathname)) {
            changedP = Promise.all([cachedCopy.text(), res.clone().text()])
              .then(function(x){ return x[0] !== x[1]; })
              .catch(function(){ return false; });
          }
          bg = changedP.then(function(changed){
            return caches.open(CACHE_NAME).then(function(c){ return c.put(event.request, copy); }).then(function(){
              if (changed) {
                self.clients.matchAll({type: "window"}).then(function(list){
                  list.forEach(function(cl){ cl.postMessage({type: "shell-updated"}); });
                });
              }
            });
          });
        }
        return res;
      });
      if (cached) { event.waitUntil(network.then(function(){ return bg; }).catch(function(){})); return cached; }
      return network.catch(function(){ return caches.match(APP_SHELL_URL); });
    })
  );
});
