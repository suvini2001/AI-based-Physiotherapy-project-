/* global self */
/**
 * sw.js — the service worker (PWA shell, Concept 2).
 *
 *  - Precache: every file of the built app is saved on install, so the app
 *    opens with no network at all (airplane mode).
 *  - Navigations (any page URL) get index.html from the cache; React Router
 *    then shows the right page.
 *  - API calls are NOT cached here. Health data goes through the app's own
 *    IndexedDB code (offline/), which knows who is logged in and clears it on
 *    logout. A service-worker cache would not.
 *  - Background Sync: when the browser fires 'sync' for our tag, tell the open
 *    pages to flush their outbox. The upload needs the patient's login, which
 *    only the page has.
 */
import { precacheAndRoute, cleanupOutdatedCaches, createHandlerBoundToURL } from 'workbox-precaching'
import { NavigationRoute, registerRoute } from 'workbox-routing'

const SYNC_TAG = 'physiotrack-outbox'

cleanupOutdatedCaches()
precacheAndRoute(self.__WB_MANIFEST)

registerRoute(new NavigationRoute(createHandlerBoundToURL('/index.html'), {
  // Never answer API or docs addresses with the app page.
  denylist: [/^\/api\//, /^\/auth\//, /^\/ws\//, /^\/docs/, /^\/openapi\.json/, /^\/patient\/me/],
}))

self.addEventListener('message', (event) => {
  if (event.data?.type === 'SKIP_WAITING') self.skipWaiting()
})

self.addEventListener('sync', (event) => {
  if (event.tag !== SYNC_TAG) return
  event.waitUntil((async () => {
    const pages = await self.clients.matchAll({ type: 'window', includeUncontrolled: true })
    for (const page of pages) page.postMessage({ type: 'sync-outbox' })
  })())
})
