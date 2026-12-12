# Glossary

One plain line per term. Add a term the first time either of us uses it.

| Term | Meaning |
|---|---|
| Ack (acknowledgement) | The server's "got it" reply to an event, sent with the event's id. Until the ack arrives, the sender keeps the event and sends it again after a reconnect. |
| Adherence | How often the patient did the prescribed exercise: here, the share of sessions that reached the target reps. |
| Assignment | A row in `physio_patient` saying which clinician looks after which patient. Only the assigned clinician may watch the live view. |
| Audit log | A record of every time a clinician looked at or exported patient data: who, what, when. |
| Back-off | Waiting longer after each failure before trying again (2 s, 4 s, 8 s … up to 60 s), so a broken server is not flooded. |
| Background Sync | A browser feature (Chrome on Android) that wakes the app's service worker when the network returns, so it can finish uploads. Safari does not have it. |
| Backpressure | What happens when data arrives faster than it can be sent on. We handle it by keeping only the newest frame instead of letting a queue grow. |
| Contract | The agreed shape of data that crosses between two halves (message names, fields, byte layout). Written in Formats.md and `contracts/`. |
| contract_version | A number in the hello message. If the two sides disagree on it, the server refuses the connection instead of misreading data. |
| CORS | The browser rule that decides which websites may call our API. We allow only our own site. |
| Dexie | A small library that makes the browser's built-in database (IndexedDB) easy to use. |
| Device token | A long-lived secret saved on the patient's device. The device trades it for a 15-minute access token whenever it is online. Revoking it cuts off a stolen phone. |
| Frame age | How long a frame waited on the server between arriving and being sent on (server clock only). |
| Handshake | The opening exchange of a connection: client says hello, server says welcome. |
| Heartbeat | A small ping every few seconds. Missing three in a row means the connection is dead even if the operating system has not noticed. |
| HSTS | A header telling browsers to use HTTPS only for our site from now on. |
| Idempotent | Doing it twice has the same result as doing it once. A retried upload with the same session_uuid stores one row, not two. |
| IndexedDB | The database inside every browser. Survives closing the app. |
| Jitter | Random variation in delay. A link with 100 ms ± 40 ms jitter delivers some packets after 60 ms and some after 140 ms. |
| Newest-frame-only | Each doctor has one slot for a frame. A new frame replaces an unsent one. A slow link skips frames instead of falling further behind. |
| Outbox | Work waiting on the device to be uploaded. Deleted only after the server confirms. |
| p50 / p95 | The median, and the value that 95% of measurements are below. p95 shows how bad the slow moments are. |
| Parity test | Checking that two implementations (browser and Python) give the same angles on the same clip. |
| persist() | `navigator.storage.persist()`: asks the browser not to delete our data when space is low. |
| Presence | Whether the patient's side is currently sending. |
| PWA | Progressive Web App: a website that can be installed like an app and opens offline. |
| Quality level | 0 to 3. Lower is better. The server lowers quality on a weak link (fewer frames, no skeleton) and raises it slowly when the link recovers. |
| Rate limiting | Allowing only so many tries per minute from one address, to stop password or token guessing. |
| Rejected list | Outbox items the server refused with a 4xx error. Kept on the device and exportable, never silently deleted. |
| Resume | After a reconnect, the doctor's side tells the server the last event number it saw, and the server sends what was missed. |
| RTT | Round-trip time: how long a message takes to go to the other side and come back. Measured with one clock, so it is trustworthy. |
| Service worker | A script the browser runs in the background for our site. It serves the saved app offline and handles Background Sync. |
| session_uuid | A random id the device gives a session once. The "receipt number" that makes sync idempotent. |
| Ticket | A single-use pass, valid 30 seconds, used to open the live WebSocket. |
| WebSocket | A connection that stays open so both sides can send at any time. Used for the live view. |
