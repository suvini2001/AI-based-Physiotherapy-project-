# N15 Docker stack: security checks over HTTPS, backup and restore

Run 2026-12-16 on one Windows laptop with Docker Desktop. Stack from
deploy/docker-compose.yml: db (PostgreSQL), api (FastAPI), caddy (HTTPS with
Caddy's local certificate for localhost). Not a public server.

## Security checks through Caddy over HTTPS
scripts/security_check_live.py --url https://localhost: 8 of 8 passed
(details in n10_security.md).

## Backup
scripts/backup.py backup inside the api container: 23,601-byte dump,
AES-256 encrypted, second copy in a separate volume.
File physio_20261216_024218.sql.enc,
SHA-256 ee028754b32feeb25a4792e99d7cc04c8311db893db9479c083e4152e68a8c95.

## Restore into an empty database
The db volume was deleted (docker volume rm deploy_db_data) and recreated
empty (PostgreSQL log: "init process complete"). Restore result:
checksum OK, database restored, every table matches.

| table | backup | after restore |
|---|---|---|
| agent_insights | 0 | 0 |
| audit_log | 3 | 3 |
| devices | 0 | 0 |
| faults | 0 | 0 |
| patients | 3 | 3 |
| physio_patient | 1 | 1 |
| physios | 0 | 0 |
| prescriptions | 2 | 2 |
| reps | 0 | 0 |
| session_feedback | 0 | 0 |
| sessions | 0 | 0 |

Limits: small test database (9 rows in 4 tables), recovery time not
measured, skeleton recordings and uploads are not in the backup, API image
built without MediaPipe so browser pose estimation was not part of this test.
