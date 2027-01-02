# Phase 5 staging runbook

**Status — staging preparation.** Keep public traffic off. The [evidence record](STAGING_EVIDENCE.md) distinguishes observed results from pending checks. The workflow has no deployment job, registry login, live provider credentials or production access.

## Build and verify one candidate

Use a reviewed commit. Review the repository access list and the history findings before using a shared runner. Disable any existing Cloudflare or hosting auto-deploy rule for the branch being tested. The workflow cannot control other integrations.

1. On a trusted Linux runner, run the verification workflow. It uses Python 3.14.11, pinned hosted dependencies, Node 22.23.2, PostgreSQL tools on PATH, Chromium and a synthetic provider. The recovery rehearsal needs the original Phase 4 Git object, so checkout uses full history. Test examples never need an actual résumé or provider key.
2. The Docker build uses a digest-pinned Linux base, binary dependencies, verified camera downloads and a content-derived static namespace. It copies the backend modules, migrations, four reviewed banks, public assets and notices. The roster, flat history, environment files, test fixtures, Git metadata and local databases are excluded. CI checks the runtime UID, forbidden paths, TLS migration, private endpoints, versioned assets and an isolated PDF parse under a read-only root. The browser run uses the frontend copied from that image with synthetic sessions.
3. For a candidate to promote, run **Verify staging candidate** manually on the reviewed ref. Record the Git SHA, CI run, image ID, archive checksum and previous working image. Keep artifact access restricted. Verify the downloaded archive with `sha256sum -c SHA256SUMS`, load with `docker load -i reviewer.tar.gz` and compare `docker image inspect --format '{{.Id}}' reviewer:<sha>` to `image-id.txt`. Obtain a registry digest after authorized upload to the private registry. Promote the identical digest across environments. The workflow retains manual archives for seven days.
4. Scan base OS packages, verify licenses and review dependency and secret reports. Investigate findings before promotion. The CI credential scan covers the checked-out tree and available commit range. A clean tree does not establish that an old key was revoked.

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
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Omit the key for offline verification. Enable a separate restricted key only after trial budget and data-sharing approval. |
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

The rehearsal uses Flask WSGI clients, synthetic identities and signed résumé receipts. It exercises real draft, submission, duplicate-request, grading and report paths, with Gemini responses simulated. Two real in-memory files exercise the parser separately. Any HTTP failure, report mismatch or missing, altered or duplicated receipt fails the run. These measurements exclude the network, hosted identity provider and external AI. Repeat against the actual staging service at the agreed cohort size before deciding capacity.

On a release incident, pause new interviews, drain writes, preserve the current database and timestamp the last acknowledged submission. If schemas are compatible, switch traffic back to the recorded previous digest with its matching assets. Verify sign-in, draft recovery, receipt retry, report totals, probes and queue processing. Do not blindly downgrade the schema or restore over live submissions. If data repair is necessary, restore the encrypted snapshot and logs into a separate database. Reconcile owners, attempts, receipts and grades, identify post-backup writes and obtain operator approval before switching. Record actual downtime, potential data loss and the decision maker. Keep admissions paused on any mismatch.

Reference guidance covers [Flask with Gunicorn](https://flask.palletsprojects.com/en/stable/deploying/gunicorn/), [trusted proxies](https://flask.palletsprojects.com/en/stable/deploying/proxy_fix/), [PostgreSQL server verification](https://www.postgresql.org/docs/current/libpq-ssl.html) and [Docker build practices](https://docs.docker.com/build/building/best-practices/).
