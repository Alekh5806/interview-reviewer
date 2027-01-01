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

A private root `.env` may contain `GEMINI_API_KEY`. With a key, resume text and selected skills can be sent to Gemini. Omit the key or leave it empty to use keyword extraction and fallback questions offline. Do not paste secrets into issue reports or commit the private file.

### Current scope

- The server stores accounts, session revocations, rate counters and per-candidate JSON history under ignored `instance/`. Local sessions expire on restart. All sessions expire after one hour. Sign out on shared devices.
- Existing `backend/interview_history.json` remains untouched. No automatic migration or merging by enrollment. The current New Session action still clears the signed-in candidate's entire practice history after confirmation.
- Until the attempt migration, use one application process. Reference answers are client-visible and the report displays saved answers without a grade. Use Print / Save PDF to export from the browser.
- Uploads accept one PDF or DOCX up to 5 MiB. Limits include 15 PDF pages, 60,000 characters with separators, 500 DOCX entries, 20 MiB expanded DOCX size and a 10-second worker deadline. Workers have a monitored 256 MiB RSS ceiling and additional Linux resource limits. Temporary handles close after parsing. This process boundary is not an OS security sandbox.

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

Fetch `GET /api/session` with same-origin credentials before signing in. Supply `data.csrfToken` as `X-CSRF-Token` on every POST. Local login accepts enrollment and DOB. Hosted login accepts an empty JSON object and returns a provider redirect. Refresh the token after sign-in. Use `POST /api/logout` with an empty JSON object to revoke a session.

Interview operations derive the candidate from the session. Omit all user IDs. API responses provide `success`, `message`, `data`, `code` and `requestId`. Login allows 20 starts per source per five minutes and five checks per account per five minutes. Interview operations share a limit of 30 requests per account and 120 per source per minute. Resume parsing also has a five-per-account minute limit.

## Offline checks

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
node --test tests/frontend.test.mjs
```

The Python suite uses temporary storage, a synthetic roster, locally signed test tokens and in-memory sample documents. The JavaScript test uses Node 22.23 or newer and DOM doubles. Neither suite needs production credentials. Run a real provider sign-in, device and browser smoke test before release.

Deployment remains on hold pending credential rotation verification, classification of the tracked roster, durable attempts, grading validation and staging checks.
