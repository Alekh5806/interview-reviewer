# Phase 5 staging runbook

**Status — staging preparation.** Keep public traffic off. The [evidence record](STAGING_EVIDENCE.md) distinguishes observed results from pending checks. The workflow has no deployment job, registry login, live provider credentials or production access.

## Build and verify one candidate

Use a reviewed commit. Review the repository access list and the history findings before using a shared runner. Review existing hosting integrations before pushing. In Cloudflare, open **Workers & Pages → the linked project → Settings → Build → Branch control**. Check the production branch and whether previews include the feature branch. Record both settings privately. See [Workers](https://developers.cloudflare.com/workers/ci-cd/builds/build-branches/) and [Pages](https://developers.cloudflare.com/pages/configuration/branch-build-controls/). A cancelled preview or an empty GitHub deployment list leaves that question open.

1. On a trusted Linux runner, run the verification workflow. It uses Python 3.14.11, pinned hosted dependencies, Node 22.23.2, PostgreSQL tools on PATH, Chromium and a synthetic provider. The recovery rehearsal needs the original Phase 4 and Phase 5 Git objects, so checkout uses full history. If an approved history cleanup changes commit IDs, update the reviewed source references in both recovery tests. Test examples never need an actual résumé or provider key.
2. The Docker build uses a digest-pinned Linux base, binary dependencies, verified camera downloads and a content-derived static namespace. It copies the backend modules, migrations, four reviewed banks, public assets and notices. The roster, flat history, environment files, test fixtures, Git metadata and local databases are excluded. CI checks the runtime UID, forbidden paths, TLS migration, private endpoints, versioned assets and an isolated PDF parse under a read-only root. The browser run uses the frontend copied from that image with synthetic sessions.
3. CI rebuilds the previous source at `661bc22` in a temporary directory, runs the candidate, previous image and candidate again, and verifies the session, draft, original receipt and report. The previous build is for isolation tests only. Never deploy or retain that baseline. Grype checks that its report belongs to the candidate image and blocks every critical finding or high finding with a known fix. Review remaining findings and their applicability before release.
4. Retention is off by default. [Manual dispatch requires the workflow on the default branch](https://docs.github.com/en/actions/managing-workflow-runs/manually-running-a-workflow). While it exists only on `feature/staging-readiness`, the repository administrator can set the Actions variable `RETAIN_STAGING_IMAGE=true` for one approved push to this exact branch. Remove the variable afterward. This is a public repository. Use a private runner and private storage instead if the artifact must be confidential. Retained artifacts expire in seven days. No image is uploaded to a registry by this workflow.
5. Record the Git SHA, CI run, image ID, archive checksum and previous working digest. Verify the archive with `sha256sum -c SHA256SUMS`, load it with `docker load -i reviewer.tar.gz` and compare `docker image inspect --format '{{.Id}}' reviewer:<sha>` to `image-id.txt`. Obtain the registry digest after an authorized private registry upload. Use that identical digest across environments. The Alpine build requires minimum patched packages and can resolve newer revisions on rebuild.
6. Verify licenses and review dependency and secret reports. Investigate findings before promotion. The CI credential scan covers the checked-out tree and available commit range. A clean tree does not establish that an old key was revoked.

For a local build on a disposable Linux runner with Docker, install `requirements-test.txt`, PostgreSQL utilities and OpenSSL. Use the repository root.

```sh
docker build -t reviewer:check .
python -m tests.release --image reviewer:check
```

This smoke test uses Linux host networking to reach a temporary TLS database on loopback and binds the test worker to loopback port 8000. Reserve that port and run only on a dedicated CI runner. No public port is needed.

## Isolate hosting and data

Use one private web service per environment. Separate databases, admin and runtime roles, OIDC clients, signing secrets, Gemini projects, quotas, backups and log access. Do not reuse local settings. Inject settings from the host at runtime and keep secrets out of build arguments, logs and shell history.

| Setting | Required value or decision |
| --- | --- |
| `APP_ENV`, `AUTH_MODE` | `staging` and `oidc` during this phase. Debug off. |
| `PUBLIC_ORIGIN` | Exact HTTPS origin, without a trailing slash. Set the health probe Host to this host. |
| `OIDC_ISSUER`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` | Staging issuer, confidential client and secret. Register the [callback and verified email flow](../README.md#hosted-sign-in-configuration). |
| `SESSION_SECRET` | Independent high-entropy secret of at least 32 characters, stable across workers. Rotation expires existing sessions and pending résumé receipts. |
| `DATABASE_URL` | Private PostgreSQL URL with a hostname, database, `sslmode=verify-full` and a trusted CA such as `sslrootcert=/run/certs/db-ca.pem`. Mount public CA read-only. |
| `TRUSTED_PROXY_HOPS` | Default 0. Use 1 only with exactly one private ingress that strips client-supplied forwarding headers and sets the actual client address and protocol. Preserve the public Host. Verify separate users are not throttled as one IP. |
| `WEB_CONCURRENCY`, `DB_POOL_SIZE` | Image defaults of 2 processes and 4 connections per process. Four threads per process. Do not preload Gunicorn. Account for 8 connections per replica, rollout overlap, migrations, grading jobs and admin reserve. |
| `GEMINI_API_KEY`, `GEMINI_MODEL`, `GEMINI_DAILY_CALL_LIMIT` | Omit the key for offline checks. A hosted key requires a positive daily request limit approved by the owner. Each provider attempt, including retries and background grading, reserves one request in the shared database before transmission. The counter resets at 00:00 UTC. Inspect `gemini_daily` in `ops-status`. |
| `RETENTION_DAYS` | Defaults to 90. Approve retention and backup deletion windows before collecting personal data. |

Terminate TLS at the managed ingress, redirect HTTP there, restrict port 8000 to the ingress, and suppress request paths with identifiers, queries, bodies, authorization and cookies in access logs. Permit only intended database, OIDC and provider traffic. Keep ingress and clients on the same origin. Cache only successful fingerprinted assets. Retain the previous asset namespace during traffic shifts or drain old pages first. Never cache API, health, HTML or sign-in responses.

Start with a 5 MiB document limit plus 64 KiB multipart overhead at the proxy. Ordinary writes are limited to 64 KiB. Allow up to 10 seconds for parsing and a 22-second provider retry budget. Start with a 45-second upstream request limit, 50-second client timeout for slow routes and 60-second graceful shutdown. Gunicorn's 60-second worker timeout is not a per-request deadline. Set bounded statement and lock timeouts on the database web role. Plan memory for two parser slots per process with a 256 MiB limit per child, plus web processes, buffers and headroom. Run as UID 10001 with a read-only root, writable bounded temporary storage, no added capabilities and no new privileges. Verify resource limits under real concurrency.

## Database and operations

1. Require an encrypted backup, restore verification and agreed recovery objectives. Use a separate migration owner. With the same image and private connection, run `flask --app backend.wsgi db-upgrade` as a one-off job before admitting traffic. Never run DDL from web workers. Phase 5 adds no migration. The ledger should contain 001 through 003.
2. Provision a non-owner role named `reviewer_web` without inherited admin privileges. Review and apply [runtime grants](../deploy/runtime-grants.sql) as the owner on the **dedicated** database. This changes public schema creation privileges. Supply only the runtime URL to the web service and grader. Use an authorized administrator for invitations, disablement and identity imports. Confirm the web role cannot create tables or insert invitations.
3. Configure `GET /health/live` for process restart and `GET /health/ready` for traffic admission. Liveness needs no database. Readiness checks the ledger and required application columns, returning 503 if unavailable. Validate write permissions with a synthetic round trip. Exclude probes from application error rates. Rate-limit external probe traffic.
4. Schedule bounded `flask --app backend.wsgi grade-pending --limit 10` runs. Allow the 75-second lease to expire after an interrupted worker. Run `flask --app backend.wsgi purge-expired` in preview mode, inspect counts and use the existing retention procedure for approved deletions. Do not run both scheduled jobs as the database owner.
5. Collect JSON events from stderr. Use `flask --app backend.wsgi ops-status` privately to inspect unexpired attempts, unfinished sessions, question sources, AI completions in the last hour, pending and failed grades and oldest submission ages. Restrict log retention and access. Do not add raw transcripts, IP addresses, user IDs, URLs or secrets to dashboards.

| Signal | Proposed action for the named operator |
| --- | --- |
| Lost, duplicate, wrong-owner or corrupted answer | Stop admissions immediately. Preserve receipts and restrict affected access. Escalate to the release and privacy owners. |
| HTTP events for `submit`, `save_draft` and `report` | Group by endpoint and status. Inspect 409 conflicts separately. Investigate p95 at or above 500 ms or 5xx at or above 1% over five minutes with sufficient traffic. Compare SQL time and query counts to pool wait and host metrics. |
| Pending grade older than five minutes or repeated failures | Check worker health, leases and provider outcomes. Keep answers saved and scores withheld. Do not replay submissions to fix grading. |
| Provider latency, `quota`, `timeouts` or fallback | Sum `calls` including retries per quota period. Divide fallback-source events by successful source-bearing requests for the same operation. Check upstream quota and stop new AI calls at the approved ceiling. |
| Provider cost | Sum reported prompt, output and thinking tokens by operation and hour. Divide hourly total usage by `ai_completed_last_hour` only when positive. Treat missing counters as unknown. Reconcile with provider billing and approved rates before quoting cost per interview. |

The daily counter limits requests, including failed ones. If it blocks grading, the report keeps the submitted answers and grading retries available. Candidates can retry after midnight UTC. Enforce the monetary ceiling separately through provider controls and trial sizing. A request can use different numbers of input and output tokens. The developer-only `tests.calibrate --live` command uses a separate direct client outside Flask. It needs its own restricted key, budget and authorization. Never run that command in CI.

Assign actual on-call and privacy contacts and send a synthetic test alert to the approved destination before a pilot. Use request IDs to investigate. Verify logs, wall-clock latency, memory and pool saturation on staging. Start a separately authorized provider trial only after a hard spending cap and alert recipients are recorded. Follow [grading validation](GRADING_VALIDATION.md).

## Rehearsals and rollback

Run these commands from the project root with the virtual environment activated. PostgreSQL tools must be on PATH. The Python commands create disposable clusters with random credentials. No existing database URL is used.

```sh
python -m tests.postgres
python -m tests.release
python -m tests.recovery
python -m tests.rehearsal --users 25 --seconds 900 --pool-size 8
python -m tests.rehearsal --users 50 --pool-size 8
```

Without Docker, `tests.release` uses a temporary TLS database, a restricted role, local loopback HTTP and the current and previous source trees. It seeds only a synthetic signed-in session. It does not contact the real identity provider. The `tests.recovery` fixture uses an in-memory one-time key to encrypt a small synthetic dump before writing it to temporary storage. The restore test checks all eight tables and replays a receipt on the earlier Phase 4 code. Test an actual managed snapshot and independently held recovery key separately.

The rehearsal uses Flask WSGI clients, synthetic identities and signed résumé receipts. It exercises real draft, submission, duplicate-request, grading and report paths, with Gemini responses simulated. Two real in-memory files exercise the parser separately. Any HTTP failure, report mismatch or missing, altered or duplicated receipt fails the run. These measurements exclude the network, hosted identity provider and external AI. Repeat against the actual staging service at the agreed cohort size before deciding capacity.

On a release incident, pause new interviews, drain writes, preserve the current database and timestamp the last acknowledged submission. If schemas are compatible, switch traffic back to the recorded previous digest with its matching assets. Verify sign-in, draft recovery, receipt retry, report totals, probes and queue processing. Do not blindly downgrade the schema or restore over live submissions. If data repair is necessary, restore the encrypted snapshot and logs into a separate database. Reconcile owners, attempts, receipts and grades, identify post-backup writes and obtain operator approval before switching. Record actual downtime, potential data loss and the decision maker. Keep admissions paused on any mismatch.

Reference guidance covers [Flask with Gunicorn](https://flask.palletsprojects.com/en/stable/deploying/gunicorn/), [trusted proxies](https://flask.palletsprojects.com/en/stable/deploying/proxy_fix/), [PostgreSQL server verification](https://www.postgresql.org/docs/current/libpq-ssl.html) and [Docker build practices](https://docs.docker.com/build/building/best-practices/).
