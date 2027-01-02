# Interview Reviewer

Flask serves both the interview pages and the API. Use one origin for the whole flow. Running the pages through Live Server or opening the files directly will not initialize a session.

## Local development on Windows

From the repository root with Python 3.14, create a virtual environment if needed and run the app.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m backend.roster
.\.venv\Scripts\python.exe -m backend.install_vision
.\.venv\Scripts\python.exe -m backend.app
```

Open [the local app](http://127.0.0.1:5000/). On a new checkout the roster command creates an ignored, synthetic account with enrollment `00000001` and DOB `01012000`. It never overwrites an existing roster. If you already have a local roster, your existing sign-in remains unchanged. Keep only synthetic data in development. Direct loopback requests only. Do not expose this development server through a tunnel or proxy.

Before switching to an older branch, pulling a commit that removes the roster, or cleaning ignored files, preserve any authorized local records in private storage outside Git. Never commit `backend/Users.xlsx`, `backend/interview_history.json`, personal documents or database exports. Removing a file from a branch leaves previous revisions intact.

### Candidate interface

The six HTML pages share `frontend/practice.css` and `frontend/ui.js`. The page styles in `frontend/assets` cover sign-in and setup, the interview studio, and history and reports including print. Flask serves the allowlisted assets directly. Keep the three local WOFF2 fonts and their license files together in the distribution. No frontend build or CDN is required.

The appearance menu offers Dark, Light and System. Dark is the initial choice. Only the appearance preference is written to `reviewer_theme`. On narrow screens the camera coach starts collapsed. Collapsing it stops the camera. The report shows topic, format and difficulty breakdowns where grading data supports them. Printing expands all reviews.

History fetches the current page of summaries, then reads progress or scores for that page with up to two concurrent detail requests. Reports use a separate authenticated read for question format and difficulty, matched by position and exact prompt. These details can appear after the main score. A failed detail request leaves the primary actions available.

### Résumé interviews and data use

Every new interview requires a signed-in candidate to upload a text-based PDF or DOCX. Drag it into the upload area or use **Browse files**. The browser first asks the application to extract technical topics, languages, project descriptions and work examples. Check the results before continuing. Headings such as Projects, Technical skills, Programming languages and Experience improve extraction. Scanned images require OCR outside the app.

- Supply `GEMINI_API_KEY` privately at runtime. For local development only, you can use the ignored root `.env`. Set `GEMINI_MODEL` to the intended model. The default is [gemini-3.1-flash-lite](https://ai.google.dev/gemini-api/docs/models/gemini-3.1-flash-lite).
- When enabling AI in staging or production, set a positive `GEMINI_DAILY_CALL_LIMIT` approved by the release owner. Web and background workers share the daily allowance. It resets at midnight UTC. The app counts requests, including retries. Set a separate spending limit and monitor costs as described in the [runbook](docs/STAGING.md).
- The setup screen requires consent before it sends the reviewed profile to Gemini. Remove sensitive details before uploading. Common contact patterns are filtered, but filtering can miss private details. Use **Replace file** to correct the input. The app discards the file and keeps an account-bound, signed copy of the extracted profile in browser memory for up to 30 minutes. Treat this receipt as private. Never log it.
- Gemini generates ten questions and server-side rubrics. For detected projects the app requires at least two project questions with references to extracted details. Detected work experience and language topics are also checked. Generated questions, references, feedback and saved topics can refer to the résumé and follow the interview retention period. The full profile is not written to the database.
- If generation fails, use the specific error message to decide when to retry. The server logs only a request ID and a safe failure category for generation errors. While the receipt is valid, retry with the same upload or choose **Start local practice** for supported topics. Local practice uses the question bank and local grading, with no further Gemini requests. The app never switches modes automatically. A valid replay in the same mode returns the existing interview. When grading generated questions Gemini receives the question, reference, criteria and submitted response. Skips and drafts stay out of grading requests.
- Without a key, local development still requires a résumé. This mode uses short-answer questions matched to supported Python, Java, SQL and data structure topics. There is no AI project generation in this mode. Enter `''` or `""` to explicitly answer with an empty string.

### On-device camera coach

Run `python -m backend.install_vision` once per checkout or build. It verifies a pinned MediaPipe runtime and Face Landmarker model before writing to the ignored `.cache/camera` directory. Include that directory with its LICENSE and NOTICE in the deployment artifact. No camera or candidate data is used by the installer.

**Enable camera** starts a mirrored video preview and runs [MediaPipe Face Landmarker](https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker/web_js) in a browser worker. The browser needs localhost or HTTPS and camera permission. The worker samples frames one at a time. No frames, measurements or camera labels are uploaded, saved or used for scoring.

The coach displays visible face count, position, approximate distance and sustained eye closure. A randomized tilt and eye movement exercise checks whether visible movements follow prompts. Some virtual camera names trigger a reminder. A webcam cannot establish alertness, identity or authenticity. Eye and position estimates can be wrong, especially under poor lighting, with glasses or with limited mobility. Candidates can type without enabling video. Missing assets, unsupported browsers or stalled video should leave typing available.

### Scoring and operations

Each new interview has six theory questions and four code-reasoning questions. No submitted code is executed. The proposed `practice-v1` policy assigns 5, 10 and 15 points to easy, medium and hard questions. Local questions award full credit for an accepted response. Open questions use two to four equally weighted criteria. The server checks evidence quotes against the response and calculates earned points rounded half up to hundredths per item. A matching quote alone cannot establish grading accuracy.

The percentage is 100 times total earned divided by total possible, rounded half up to the nearest integer. Skips earn zero and remain in the denominator. Pending or unavailable grades withhold the percentage. Reports and **Print / Save PDF** use the same saved results. Interviews started before migration `003_grading.sql` have no rubric and remain unscored. Use the database upgrade procedure below for PostgreSQL before starting this version.

Opening a submitted report processes one pending answer per request. **Retry unavailable grades** requeues eligible failures up to three grading attempts per answer. An interrupted job can be reclaimed after its 75-second lease expires. To finish work while candidates are away, schedule bounded runs of the following command using the same environment, database and model as the web service. Each run exits after the batch. Processing AI jobs can incur provider charges. For local use only, set `$env:AUTH_MODE = "local"` in the shell first.

```powershell
.\.venv\Scripts\python.exe -m flask --app backend.app grade-pending --limit 50
```

Run the [synthetic grading review](docs/GRADING_VALIDATION.md) before a pilot and after model or rubric changes. Treat these scores as practice feedback only.

### Candidate controls

Typing works without camera or microphone permissions. **Enable camera** requests video only. The preview stays on the device. **Dictate in English** uses browser speech recognition where supported. Starting dictation stops narration so the microphone can capture your answer. Browser speech services may process audio or question text externally. All three tools are optional and stop when you hide or leave the page.

**Auto-read** is on by default in supported browsers. Each time a question opens, the browser reads the prompt once. You can pause, resume, or replay it. Uncheck **Read each question aloud** before starting or turn off **Auto-read** in the studio to keep this tab quiet. If automatic playback is blocked, choose **Read aloud**. You can type at any time.

Coding and debugging questions show the snippet below the prompt. Narration skips the snippet. **Copy code** copies the original indentation without the line numbers. In the report, expand a question to see its code again.

Review dictated text before submitting. A submitted answer or skip is final. Open **My interviews** to resume work or read previous reports. **Print / Save PDF** becomes available once the report has a final score.

### Saved interviews

- Select **My interviews** on the setup page to resume a saved interview or open a previous report. After signing back in, choose the same interview. Question order and the last acknowledged draft are stored on the server, including on the first question.
- Wait for **Draft saved** or use **Save and exit** before leaving. The editor autosaves after 600 ms of inactivity. If a submission response is lost, **Retry** repeats its request ID. Conflicting edits from another tab require reloading. Copy any unsaved changes first.
- **New interview** preserves history. **End early** closes an unfinished attempt permanently. **Delete** requires separate confirmation and removes only that attempt and its related records.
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

Use the [Phase 5 staging runbook](docs/STAGING.md) for image builds, protected configuration, health probes, load testing, recovery and rollback. The release image runs `backend.wsgi:app` behind HTTPS. Set `APP_ENV=staging` or `production`, `AUTH_MODE=oidc` and a dedicated PostgreSQL URL with `sslmode=verify-full`. Keep hosted settings in the platform secret store. The sample environment file is for local development.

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
| Create or list | `POST /api/attempts` or `GET /api/attempts?page=1` | Create with resumeToken and a boolean useAI. The server derives topics and the retry key from the receipt. Lists return ten items per page. |
| Start or resume | `POST /api/attempts/{id}/start` or `GET /api/attempts/{id}` | Start with an empty JSON object. Active attempts reuse the saved question set. |
| Save a draft | `PUT /api/attempts/{id}/questions/{qid}/draft` | Send text and revision. Use the returned revision for the next write. |
| Submit | `PUT /api/attempts/{id}/questions/{qid}/submission` | Send requestId, revision and action. Include answer only for the answer action. Retry identical submissions with the same requestId. |
| Extract résumé | `POST /api/parse-resume` | Upload one multipart resume. Returns a profile and resumeToken. The browser omits the legacy useAI flag so extraction stays local. Explicit useAI=true on this endpoint permits Gemini to extract extra skills from filtered technical lists. |
| Grade or retry | `POST /api/attempts/{id}/grade` or `POST /api/attempts/{id}/retry-grading` | Empty JSON object. Process one pending answer or requeue eligible failed answers. |
| Report | `GET /api/attempts/{id}/report` | Available after all questions have been submitted or skipped. |
| End or delete | `POST /api/attempts/{id}/abandon` or `DELETE /api/attempts/{id}` | End with an empty object. Deletion requires confirm equal to the attempt ID. |

## Offline checks

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-test.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
node --test tests/frontend.test.mjs
```

The Python suite uses temporary storage, a synthetic roster, locally signed test tokens and in-memory sample documents. The JavaScript test uses Node 22.23 or newer and DOM doubles. Neither suite needs production credentials. With PostgreSQL utilities on PATH, run `python -m tests.postgres` for the integration suite. It uses a temporary password-protected cluster on a random loopback port with one schema per test and removes the test cluster on exit. See [candidate experience checks](docs/CANDIDATE_CHECKS.md) for the optional Playwright suite, accessibility checks and manual device validation. Run a real provider sign-in and device smoke test before release.

Deployment remains on hold pending [Phase 5 verification](docs/STAGING_EVIDENCE.md), including the public history review, credential retirement, actual hosting controls and grading validation.
