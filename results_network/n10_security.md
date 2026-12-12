# N10 security checks (plan: E5)

Run 2026-12-12T11:18:41+00:00 against `http://127.0.0.1:54985` with scripts/security_check_live.py.

| # | Owner | Check | Result | Detail |
|---|---|---|---|---|
| 1 | A | Every data route needs a login | PASS |  |
| 2 | A | Forged and misused tokens are refused | PASS |  |
| 3 | A | A patient cannot read another patient's data | PASS | 403, 403 |
| 4 | A | Old unauthenticated routes are gone | PASS |  |
| 5 | B | Live channel: only the right people get in | PASS |  |
| 6 | B | Security headers (and HTTPS when deployed) | PASS |  |
| 7 | B | CORS allows our site and no other | PASS | evil allowed=False, ours allowed=True |
| 8 | B | Repeated bad device logins are slowed down (429) | PASS | codes [401, 401, 401, 401, 401, 429, 429, 429, 429, 429, 429, 429] |

8 of 8 passed.
