# Interview Reviewer

Flask serves both the interview pages and the API. Use one origin for the whole flow. Running the pages through Live Server or opening the files directly will not initialize a session.

## Local development on Windows

From the repository root with Python 3.14, create a virtual environment if needed and run the app.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m backend.app
```

Open [the local app](http://127.0.0.1:5000/). This standalone command always uses local mode. Use only synthetic roster details in development. The active worksheet of `backend/Users.xlsx` needs a header row followed by enrollment (text, preserve leading zeros) and date of birth. Enter DOB as DDMMYYYY. Direct loopback requests only. Do not expose this development server through a tunnel or proxy.

### Practice modes and data use

Enter up to ten comma-separated topics, with or without a resume. Check suggestions before continuing. The default local mode works without a Gemini key. It uses keyword extraction and a curated subset of 64 questions from the four 200-item banks. Supported topics include SQL, data structures, Java and Python. If none match, the candidate receives a labeled general set. Local checks expect a short term or output and can miss valid paraphrases. Use `''` or `""` to explicitly answer with an empty string.

To offer AI practice, provide `GEMINI_API_KEY` privately through the process environment or an ignored root `.env`. Choose `GEMINI_MODEL` explicitly for staging. The default is [gemini-3.1-flash-lite](https://ai.google.dev/gemini-api/docs/models/gemini-3.1-flash-lite). Do not commit credentials. The optional checkbox starts unchecked.

- Opting in **before import** allows up to 2,400 characters from labeled technical lists to go to Gemini. Common contact lines are filtered. Remove personal information first because filtering is imperfect. Unchecking later cannot recall an earlier request.
- Opting in **at setup** allows selected skills and tone to go to Gemini for generation. For generated questions, the submitted answer, question, reference and criteria go to Gemini for grading after the interview is submitted. Avoid sensitive details in these fields. Drafts, skips and local answers are excluded.
- A provider failure at generation falls back to a labeled local or general set. A grading failure on an open answer preserves the submission and leaves the grade unavailable.

### Scoring and operations

Each new interview has six theory questions and four code-reasoning questions. No submitted code is executed. The proposed `practice-v1` policy assigns 5, 10 and 15 points to easy, medium and hard questions. Local questions award full credit for an accepted response. Open questions use two to four equally weighted criteria. The server checks evidence quotes against the response and calculates earned points rounded half up to hundredths per item. A matching quote alone cannot establish grading accuracy.

The percentage is 100 times total earned divided by total possible, rounded half up to the nearest integer. Skips earn zero and remain in the denominator. Pending or unavailable grades withhold the percentage. Reports and **Print / Save PDF** use the same saved results. Interviews started before migration `003_grading.sql` have no rubric and remain unscored. Use the database upgrade procedure below for PostgreSQL before starting this version.

Opening a submitted report processes one pending answer per request. **Retry unavailable grades** requeues eligible failures up to three grading attempts per answer. An interrupted job can be reclaimed after its 75-second lease expires. To finish work while candidates are away, schedule bounded runs of the following command using the same environment, database and model as the web service. Each run exits after the batch. Processing AI jobs can incur provider charges. For local use only, set `$env:AUTH_MODE = "local"` in the shell first.

```powershell
.\.venv\Scripts\python.exe -m flask --app backend.app grade-pending --limit 50
```

Run the [synthetic grading review](docs/GRADING_VALIDATION.md) before a pilot and after model or rubric changes. Treat these scores as practice feedback only.

### Saved interviews

- Select **My interviews** on the setup page to resume a saved interview or open a previous report. After signing back in, choose the same interview. Question order and the last acknowledged draft are stored on the server, including on the first question.
- Wait for **Draft saved** or use **Save and exit** before leaving. The editor autosaves after 600 ms of inactivity. If a submission response is lost, **Retry** repeats its request ID. Conflicting edits from another tab require reloading. Copy any unsaved changes first.
- **New Session** preserves history. **End early** closes an unfinished attempt permanently. **Delete** requires separate confirmation and removes only that attempt and its related records.
- Reports show the stored submission time, responses, explicit skips and server-held references. Grading jobs are recorded atomically with answers. All-skipped attempts need no jobs.
- By default new interviews expire 90 days after creation. Set `RETENTION_DAYS` before creation to choose a different period. Expired attempts are inaccessible even before physical cleanup. In the correct environment, inspect counts with `python -m flask --app backend.app purge-expired`. Only the explicit `--apply` option permanently removes them. Schedule cleanup in the hosting environment after the retention period is approved. Old JSON files and backups require their own retention policy.
- Local sign-in sessions expire on restart. All sign-in sessions expire after one hour. Sign out on shared devices.
- Uploads accept one PDF or DOCX up to 5 MiB. Limits include 15 PDF pages, 60,000 characters with separators, 500 DOCX entries, 20 MiB expanded DOCX size and a 10-second worker deadline. Workers have a monitored 256 MiB RSS ceiling and additional Linux resource limits. Temporary handles close after parsing. This process boundary is not an OS security sandbox.

## Data storage and migration

Development defaults to SQLite in the ignored `instance/local-identity.sqlite3` file. Its schema upgrades automatically and preserves existing account IDs. Local sign-in still validates enrollment and DOB against the workbook. To exercise PostgreSQL locally set `LOCAL_DATABASE_URL` to a dedicated development database and run the upgrade command below before starting the server.

Hosted OIDC requires a separate `DATABASE_URL` pointing to a private PostgreSQL database. Use a PostgreSQL URL with the role, password, host, port and database, and configure TLS for hosted connections. Do not share databases between environments. The application never provisions a database, reads unrelated services or guesses credentials. PostgreSQL schema upgrades are explicit.

### Cutover procedure

1. Back up existing data and practice restoration on a copy. Pause writes. Use the appropriate identity mode and database URL for the destination. In a separate PowerShell session for **local mode only**, set `$env:AUTH_MODE = 'local'`. For hosted operations use `oidc` and the settings below.
2. Run versioned migrations against the dedicated database. The upgrade command serializes upgrades and records applied versions. Do not edit an applied SQL migration.
3. Inspect the legacy counts. The identity import is only for Phase 1. It does not copy Phase 2 interviews between databases. Choose the destination before collecting real attempts. For a PostgreSQL transition from Phase 1, dry-run identity transfer using the matching SQLite database. Confirm source count equals existing plus new. Rerun with `--apply` to transfer mappings and disabled flags only. Conflicts roll back the entire batch. Recheck counts. Users sign in again.
4. The optional workbook import only seeds local account IDs. Use a reviewed, private copy with text enrollment cells. Invalid dates, duplicate IDs and numeric identifiers are excluded. Verify any numeric IDs against the authoritative roster before converting them to text, preserving leading zeros. DOB is not copied. No roster is imported into hosted mode.
5. Keep the original flat JSON history files isolated. They lack reliable attempt boundaries and are excluded from live reads and writes. Reconcile any nonempty arrays manually before deciding how to archive them. Neither the audit nor the migration modifies these originals.
6. Test login, setup, resume, retry and report access before reopening writes. For rollback, stop traffic, preserve new submissions, then revert the application and data to a consistent backup. Never roll back over new accepted answers.

Example PowerShell commands for a **local PostgreSQL** cutover after setting `LOCAL_DATABASE_URL` in your private environment. Run identity transfer only if the Phase 1 source file exists. For hosted transfer use the hosted configuration and `instance/oidc-identity.sqlite3` instead.

```powershell
$env:AUTH_MODE = "local"
.\.venv\Scripts\python.exe -m flask --app backend.app db-upgrade
.\.venv\Scripts\python.exe -m flask --app backend.app audit-legacy
.\.venv\Scripts\python.exe -m flask --app backend.app import-identities instance/local-identity.sqlite3
.\.venv\Scripts\python.exe -m flask --app backend.app import-roster backend/Users.xlsx
```

The last two commands perform dry runs. The audit only reports aggregate counts.

## Hosted sign-in configuration

For integration testing with a trusted institutional OpenID Connect provider, use the Flask factory `backend.app:create_app()` behind HTTPS. The default factory mode is `oidc`. Keep hosted and local data directories private and separate. Never use `AUTH_MODE=local` for hosted environments.

1. Register a confidential authorization-code client with PKCE (S256), issuer discovery, the `openid email` scopes and verified email in the signed ID token. Register the exact callback `https://your-host/auth/callback`.
2. Configure `PUBLIC_ORIGIN` without a trailing slash, exact `OIDC_ISSUER`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` and an independent, randomly generated `SESSION_SECRET` of at least 32 characters. Missing settings stop hosted startup. Keep TLS, static assets and API under the same host. Suppress query strings on access logs, especially at the callback. Use a trusted ingress that correctly sets the client address in the WSGI environment. The app does not trust forwarded IP headers.
3. Run the management command in the same environment as the hosted instance. Invite adds an allowlist entry, without sending email. The first verified sign-in binds it to a provider subject. Disabling revokes the candidate's sessions. Enabling requires a fresh sign-in.

```powershell
.\.venv\Scripts\python.exe -m flask --app backend.app candidate invite candidate@example.test
.\.venv\Scripts\python.exe -m flask --app backend.app candidate disable candidate@example.test
.\.venv\Scripts\python.exe -m flask --app backend.app candidate enable candidate@example.test
```

### API contract

Fetch `GET /api/session` with same-origin credentials before signing in. Supply `data.csrfToken` as `X-CSRF-Token` on every POST, PUT and DELETE. Local login accepts enrollment and DOB. Hosted login accepts an empty JSON object and returns a provider redirect. Refresh the token after sign-in. Use `POST /api/logout` with an empty JSON object to revoke a session.

Interview operations derive the candidate from the session. Omit all user IDs. API responses provide `success`, `message`, `data`, `code` and `requestId`. Login allows 20 starts per source per five minutes and five checks per account per five minutes. Question generation, parsing, grading and retry share a limit of 30 requests per account and 120 per source per minute. Setup allows 30 new attempts per account per minute. Resume parsing also has a five-per-account minute limit.

| Operation | Endpoint | Request details |
|---|---|---|
| Create or list | `POST /api/attempts` or `GET /api/attempts?page=1` | Create with skills, persona, a unique requestId and optional boolean useAI (default false). Lists return ten items per page. |
| Start or resume | `POST /api/attempts/{id}/start` or `GET /api/attempts/{id}` | Start with an empty JSON object. Active attempts reuse the saved question set. |
| Save a draft | `PUT /api/attempts/{id}/questions/{qid}/draft` | Send text and revision. Use the returned revision for the next write. |
| Submit | `PUT /api/attempts/{id}/questions/{qid}/submission` | Send requestId, revision and action. Include answer only for the answer action. Retry identical submissions with the same requestId. |
| Suggest skills | `POST /api/parse-resume` | Multipart resume and optional useAI string true or false. |
| Grade or retry | `POST /api/attempts/{id}/grade` or `POST /api/attempts/{id}/retry-grading` | Empty JSON object. Process one pending answer or requeue eligible failed answers. |
| Report | `GET /api/attempts/{id}/report` | Available after all questions have been submitted or skipped. |
| End or delete | `POST /api/attempts/{id}/abandon` or `DELETE /api/attempts/{id}` | End with an empty object. Deletion requires confirm equal to the attempt ID. |

## Offline checks

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
node --test tests/frontend.test.mjs
```

The Python suite uses temporary storage, a synthetic roster, locally signed test tokens and in-memory sample documents. The JavaScript test uses Node 22.23 or newer and DOM doubles. Neither suite needs production credentials. With PostgreSQL utilities on PATH, run `python -m tests.postgres` for the integration suite. It uses a temporary password-protected cluster on a random loopback port with one schema per test and removes the test cluster on exit. Run a real provider sign-in, device and browser smoke test before release.

Deployment remains on hold pending credential rotation verification, classification of the tracked roster, database cutover, grading validation and staging checks.
