# Load test (k6)

`k6-load.js` simulates real users: each virtual user (VU) logs in once, then
loops over the invoices page (list + summary cards), the dashboard
(analytics, subscription, recent activity), the team page, and every 10th
loop creates a draft invoice. 1–2 s of "think time" between pages.

## Run it

Run it against a **copy** of the app, never the live site (it would slow
the other projects on the same server). Auth is rate limited per IP, and
every k6 request comes from one IP, so start the copy with:

```
THROTTLE_LOGIN_RATE=100000/min
THROTTLE_LOGIN_EMAIL_RATE=100000/min
THROTTLE_TOKEN_REFRESH_RATE=100000/min
LOGIN_MAX_FAILURES_PER_IP_EMAIL=100000
LOGIN_MAX_FAILURES_PER_EMAIL=100000
```

and seed it (`python manage.py seed_demo`). Then:

```
k6 run --no-usage-report -e BASE_URL=http://localhost:8080 -e VUS=50  loadtest/k6-load.js
k6 run --no-usage-report -e BASE_URL=http://localhost:8080 -e VUS=100 loadtest/k6-load.js
k6 run --no-usage-report -e BASE_URL=http://localhost:8080 -e VUS=200 loadtest/k6-load.js
```

Each run: 20 s ramp-up, 60 s at full load, 10 s ramp-down
(`-e RAMP=… -e HOLD=…` to change). Thresholds: error rate < 1 %, p95 < 800 ms.

## Results (13 Dec 2026)

Setup: the production stack (nginx → gunicorn with `config.settings.production`,
5 workers × 2 threads → PostgreSQL 16 + Redis) on a **2-CPU** cloud machine,
with k6 itself running on the same 2 CPUs. 5,000+ invoices in the demo
workspace. Numbers on the real server (4 ARM cores, k6 elsewhere) will be
better; treat these as a floor.

| VUs | p95 (all requests) | Error rate | Requests/s | Invoices list p95 | Login p95 |
| --- | --- | --- | --- | --- | --- |
| 50 | 41 ms → **32 ms** | 0.01 % → **0 %** | 148 → 149 | 47 ms → **31 ms** | 332 ms → 817 ms* |
| 100 | 410 ms → **299 ms** | 0.01 % → **0 %** | 197 → **219** | 694 ms → **437 ms** | 1.65 s → 1.88 s* |
| 200 | 2.04 s → **1.94 s** | 0.01 % → **0 %** | 172 → **197** | 2.40 s → **2.23 s** | 9.6 s → 9.5 s* |

(before → after the fix below)

**Slowest endpoint: login.** It is slow on purpose: the password hash
(PBKDF2, Django's default) costs ~200 ms of CPU per login, which is what
makes stolen password hashes expensive to crack. It was left as it is
(auth must not be weakened). In this test all VUs log in during the 20 s
ramp-up, which piles up on 2 CPUs; real users log in once per session.
*Login p95 moves with how much CPU the other requests leave free.

**Slowest data endpoint: the invoices list**, fixed:
- the list, the summary cards and the paging run in PostgreSQL with new
  indexes (organization + date, organization + status) instead of the
  browser loading every invoice;
- responses are cached in Redis per organization and query string, and
  every invoice write (create, edit, send, pay, delete, items) drops that
  organization's cache, so nobody sees stale data;
- result: p95 −37 % at 100 VUs and +11 % throughput, 0 errors.

At 200 VUs the 2-CPU test machine is the limit (CPU 100 %). On the server,
scale with `WEB_CONCURRENCY` (gunicorn workers, default 2 × CPU + 1).
