# Interview Reviewer | Production readiness review and delivery roadmap

**Reviewed 1 January 2027** · Branch `atri/sync-seven-commits` · Commit `17a526a` · 28 tracked files

**Release decision — Hold deployment.** A candidate can complete an interview without a single answer being evaluated, receive a persuasive numerical score and download it as a report. The API also lacks a trusted candidate identity and can report success after losing an answer. Fix those issues before inviting users or scaling the service.

This is a plan for a **private practice interview pilot**, followed by a controlled rollout. The proposed scope is a signed-in candidate choosing skills and a tone, answering ten questions by keyboard or optional voice, and receiving an honest, recoverable report. Code questions initially accept text for review. Executing code, proctoring and using scores for hiring or academic decisions would require separate design and validation.

## 1. Decision summary

| Priority | Deliverable | Why it comes here | Required before moving on |
|---|---|---|---|
| P0 · Phase 0 | Contain data exposure and capture current behavior | Protect candidate records and avoid preserving misleading results | Credential review, synthetic fixtures, agreed product rules and reproducible failure cases |
| P0 · Phase 1 | Secure identity and consistent API boundaries | Every attempt needs an authenticated owner | Server authentication, isolation, safe text rendering and request limits pass tests |
| P0 · Phase 2 | Durable attempts and reliable submissions | Grading and recovery need an authoritative record | One durable answer per question, recoverable failures and separate attempts |
| P0 · Phase 3 | Credible questions, evaluation and reports | This is the product's central promise | All scored results trace to reviewed evidence and failures remain visible |
| P1 · Phase 4 | Complete the accessible candidate flow | Connect the new contracts across all five pages | Full typed journey works on mobile and desktop without device access |
| P1 · Phase 5 | Prove reliability and capacity in staging | Verify the release under real operating conditions | Agreed quality, privacy, recovery, cost and load gates pass |
| P1 · Phase 6 | Pilot, monitor and progressively release | Limit impact while validating the live service | Pilot reviewed, rollback proven and wider rollout explicitly approved |

P0 blocks use with real candidate data or reliance on results. P1 is required for the proposed production scope. P2 items at the end can wait. Each phase includes tests. Complete its exit checks before advancing. The phases describe dependencies, not calendar estimates.

## 2. Current architecture and review coverage

The application is a Flask API plus five standalone HTML pages with inline JavaScript and CSS. The pages exchange state through `sessionStorage`. The API reads an Excel roster, rewrites one JSON history file and calls Gemini synchronously through a process-wide `InterviewAgent`. There is a dedicated resume extraction service. The independent evaluator and four question banks are outside the active interview path.

| Step | What happens today | Main consequence |
|---|---|---|
| Sign in | `login.html` posts enrollment and DOB to `/api/login`. Flask scans the workbook, then returns the enrollment. | The browser stores a login flag. Later calls have no authenticated server identity. |
| Set up | `selection.html` submits a PDF or DOCX to `/api/parse-resume`. Local extraction feeds a Gemini prompt plus keyword matching. | Skills and persona go into tab storage. There is no review or manual alternative. |
| Prepare | `instruction.html` describes the experience and navigates to the interview. | Promises include live scoring and a lip-synced avatar. The implementation uses browser speech synthesis and a webcam preview. |
| Interview | `interview.html` requests devices, fetches `/api/generate-questions`, then sends answers or skips to `/api/evaluate-answer`. | The browser holds reference answers and progress. It advances even when a request fails. |
| Report | `result.html` requests `/api/history`, calculates scores locally and offers a PDF. New Session calls `/api/clear-session`. | One candidate's attempts can merge. Restarting can erase the entire history for that ID. |

**Keep the recent improvements.** Configuration is centralized, the current key comes from the environment, CORS has a narrow local allowlist, login validates dates, and several routes use a consistent response envelope. The parser handles multiple document formats, checks upload size and signatures, rejects encrypted or unreadable PDFs, and reads DOCX tables. The synthetic fixtures are a useful foundation.

### Evidence collected

| Review check | Result |
|---|---|
| Local environment | Python 3.14.2. All 20 installed versions matched `requirements.txt`. `pip check` found no broken requirements. This does not establish clean-install compatibility or dependency security. |
| Existing resume scripts | Both extraction cases, three invalid-file checks and six API cases passed. Valid API calls mocked AI. The invalid-file script prints failures without failing the process. |
| Synthetic login and answer flow | A mock workbook produced 200, 401 and 400 for matching, mismatched and invalid dates. No session cookie was issued. Correct and incorrect answers both returned HTTP 200 with “Evaluation unavailable.” Repeated submissions appended extra history entries. |
| Simulated storage failure | A mocked write raised an error during a skip. The route still logged a save and returned HTTP 200. |
| Report arithmetic from source | A nonempty attempt with only unavailable evaluations yields **84%** after rounding (85 logic, 85 posture, 80 confidence). All skips yield **15%** because each gets 50 posture points. Efficiency displays 90% in either case. These are calculated outcomes, not browser observations. |
| Provider substitutes | An offline generation call returned nine theory questions and one tagged coding. A simulated five-item response missing answer and type fields was accepted. A mocked skills response retained duplicate casing and an unsupported skill. |
| Stored data, inspected in aggregate | The tracked workbook has four populated pairs with parseable dates. The tracked history has one key and zero answers. Whether the roster is synthetic is unknown. No candidate values are reproduced here. |
| History processing cost | Synthetic in-memory JSON parse and indented reserialization took median **0.5 / 4.6 / 56.5 ms** at **100 / 1,000 / 10,000** answers respectively. Five runs per size, ten answers per group, 650 text characters per answer across fields. Excludes disk, contention, HTTP and AI. This measures growth in work per write, not production throughput. |

Reviewed application source, page markup, styles, scripts, configuration, test fixtures, tracked data structure, dependencies, documentation and recent Git changes. The browser host was unavailable and Chrome access was not approved. UI observations below come from source. No live Gemini calls, real candidate sign-ins, device tests, PDF renders, deployment, full load tests or penetration tests were performed. No claim of model availability, compliance or production performance is implied.

## 3. Prioritized findings and fixes

Source locations are relative to the reviewed commit. Each finding points to the phase responsible for closing it.

### Release blockers

| ID | Evidence and impact | Action |
|---|---|---|
| B1 · Exposure | Commit `645920e` removed a long literal API key assignment. Rotation is unverified. `backend/Users.xlsx` and `backend/interview_history.json` remain tracked. `backend/agent.py:53–56,135,164,285` places keys in request URLs and prints skill data. `backend/app.py:315,348` logs identifiers. | **0–1** Verify revocation, restrict repository and artifact access, replace data with synthetic fixtures, redact logs and use header-based provider authentication. |
| B2 · Identity | `backend/app.py:222–307,360–388,439–540` accepts caller-supplied IDs for history, clearing and submissions. Login issues no session. Upload and generation have no server access checks. `frontend/login.html:435–439` only sets browser flags. | **1** Authenticate once, derive the owner server-side, check every protected operation, remove guest fallbacks, add expiry, logout and quotas. |
| B3 · Unsafe rendering | `frontend/interview.html:791–795` and `frontend/result.html:357–361,399–429` interpolate skills, identifiers, prompts, answers and feedback into HTML. Code samples can render incorrectly and stored text can become active markup. | **1** Build elements with text nodes, preserve whitespace and verify literal display in reports and exports. |
| B4 · False success | `backend/app.py:194–218,331–353` turns read errors into empty state and suppresses write errors. Whole-file replacement can lose concurrent updates. `frontend/interview.html:660–712` ignores response status, advances on failure and leaves the competing action enabled. | **2** Use transactions, unique submissions, one pending UI action and retry with the same request ID. Distinguish saved from evaluated. |
| B5 · Attempt boundaries | `frontend/interview.html:595–639,714–718` regenerates on index zero and clears the draft on render. `frontend/result.html:471–490` clears all history and navigates even on failure. Reports use the viewing date. | **2** Store ordered questions and progress by attempt. Resume from server state, preserve drafts securely and use the recorded completion time. Separate restart from deletion. |
| B6 · Broken evaluation | `backend/app.py:321–329` calls a missing `InterviewAgent.evaluate_response`. The unused `backend/evaluator.py:8–23` uses substring matching, including partial credit for an empty string against a nonempty reference. `frontend/result.html:375–466` assigns points from wording and constants. | **0, 3** Suppress unsupported metrics immediately in any demo. Implement a tested rubric, explicit grading states and server-calculated results. |
| B7 · Question integrity | `backend/agent.py:162–192` asks for ten but accepts five or an unchecked nested list. `backend/app.py:278–294` and `frontend/interview.html:614–633` each have a different single-question fallback. Reference answers are sent to the client and accepted back as authoritative report content. | **3** Create one validated set on the server. Return only candidate-facing fields until review. Use one curated fallback. |
| B8 · Deployment | `backend/app.py:562–563` starts the debug server on all interfaces when run as a module. `backend/config.py:69–71` allows one development origin. Four frontend pages hardcode a loopback API address. A deployed browser would target the candidate's own machine. | **0, 1, 5** Keep development local, use relative API paths and deploy behind HTTPS with a production WSGI server. |

### Reliability, quality and UX

| ID | Observation | Recommended change |
|---|---|---|
| Q1 · API consistency | Login, resume and clear use envelopes. History returns an array, generation a list and evaluation a string. Several paths use `request.json` directly. `backend/config.py:22–35` requires a key even for local parsing. | **1** Define schemas, JSON errors and operation-specific limits. Split startup configuration from parser constants and inject provider doubles in tests. |
| Q2 · Resume trust | `backend/services/resume_parser.py:41–58,91–142,207–238` checks 5 MiB on input but has no explicit expanded-size, page, CPU or extracted-text budget. `backend/agent.py:212–289` sends the first 2,000 characters, merges keywords from the full text and truncates at ten. Model suggestions are not checked against evidence. | **1, 3–4** Bound processing, minimize personal information, extract from relevant sections, verify and deduplicate suggestions, and allow corrections or manual entry. |
| Q3 · AI reliability | `backend/agent.py:37–159` reads one discovery page and caches a chosen model indefinitely. Discovery and generation have respective 10 and 20 second request timeouts. Failures collapse to generic fallbacks. | **3, 5** Validate a configured model in staging, classify errors, bound overall latency, record fallback use and control per-user spend. |
| Q4 · Media | `frontend/interview.html:587–592,726–831` waits for combined camera and audio access before loading questions. A pending prompt can stall setup. Speech recognition and audio context can be absent. Stopping dictation does not stop the existing capture tracks. Brightness is treated as posture. | **4** Start with typing. Request devices independently on demand, handle unsupported and denied states, release tracks, and remove unsupported behavioral judgments. |
| Q5 · Accessibility | `frontend/login.html:25–39,324–343` lacks label associations and uses a clickable span. `selection.html:218–245` uses clickable divs. `interview.html:41–66,559–578` combines a fixed 350 px sidebar with hidden overflow and an unnamed mic button. `result.html:68–105,182–185` uses fixed columns. | **4** Add semantic controls, visible focus, scrollable layouts, narrow-screen stacking, accessible status updates and reduced motion. Verify with actual browsers. |
| Q6 · Export | `frontend/result.html:16,493–524` depends on a CDN script, captures the report at double scale and only restores the UI on success. The filename contains the enrollment. | **4** Provide print styles and failure recovery, pin reviewed assets, use a neutral filename and test long, multipage reports. |
| Q7 · Maintainability | Five inline scripts repeat canvas effects, storage and request logic. Backend routes mix validation, storage and provider behavior. No tracked CI, deployment manifest or operating guide. Git treats UTF-16 `requirements.txt` as binary. | **1–5** Extract shared modules, isolate services, normalize requirements to UTF-8, document setup and automate checks. Remove obsolete imports, stale comments and unused code once covered. |

## 4. Proposed architecture

Keep one Flask application and the five-page flow. Introduce a Flask application factory with environment-specific configuration, route groups for authentication, attempts and reports, and services for extraction, question selection and grading. Use a repository layer for database access and one provider adapter for Gemini. Move the browser's API client, page state, media handling and shared styles into separate modules. A frontend framework migration is optional.

**Suggested production topology**

```text
Browser
  └── HTTPS on one origin
      ├── Static pages and versioned assets
      └── /api → production WSGI → Flask
                                  ├── PostgreSQL
                                  ├── bounded document processing
                                  └── provider adapter → Gemini
```

Use PostgreSQL migrations and transactions for the proposed pilot. A database-backed grading job can be committed alongside each answer if evaluation needs background processing. Add a separate worker when measured latency or retry requirements justify it. Keep session and job state shared across replicas. Do not add a distributed cache or split services before measuring the bottleneck.

| Record | Minimum information and invariant |
|---|---|
| Candidate and login session | Internal ID, verified identity reference, account status and session expiry. Keep enrollment as a string if needed. Avoid retaining DOB after verification if it serves no other approved purpose. |
| Attempt | Owner, status, timestamps, selected skills, tone, consent version and question-set version. Only the owner can resume or read it. |
| Attempt question | Attempt ID, unique position, question ID, type, prompt snapshot, reference and rubric version. Freeze the set at start. |
| Submission | Question ID, action (answer or skip), text, received time and request ID. Enforce one final submission per attempt question. Keep drafts separate. |
| Evaluation | Submission ID, grading status, points, maximum, feedback, rubric and provider version. Only a validated completed evaluation can contribute earned points. |

**Proposed API transition.** Keep the current login and parsing paths while updating clients and server together. Add current-session and logout endpoints. Create an attempt with `POST /api/attempts`, resume with `GET /api/attempts/{id}`, submit with `PUT /api/attempts/{id}/questions/{qid}/submission` and fetch the report with `GET /api/attempts/{id}/report`. Provide a paginated owner history. Retire ID-based history, clear and evaluation routes after cutover. Never leave old routes accessible as an alternate path.

## 5. Delivery phases and acceptance checks

### Phase 0 · Protect data and capture a baseline

**Objective** — Make further development safe and agree on what a valid interview means. No dependencies.

1. Confirm repository visibility and who has had access. Verify that the historical key was revoked. If uncertain, replace and revoke it, review usage and set quota alerts. Keep production secrets out of local samples and builds. Do not publish the project root as static content.
2. Determine whether any roster or historical records are real. Protect required originals outside Git, substitute generated fixtures, and exclude runtime data from version control and build contexts. Assess older commits and shared copies separately. Coordinate any history rewrite with collaborators.
3. Keep demos isolated with synthetic data. Hide unsupported scores and label evaluation unavailable until Phase 3. Agree on product name, question mix, retry and skip rules, privacy notice, retention periods, provider terms and initial audience.
4. Turn the observed failures into reproducible characterization tests with a mock workbook, temporary storage and fake provider. Start CI on pull requests. Document clean setup, test commands and development configuration.

**Exit** — A clean checkout can run offline checks with synthetic inputs. Credential disposition and data handling are documented. Known defects have tracked tests, and the product owner has approved what a score means.

### Phase 1 · Establish identity and safe API contracts

**Depends on Phase 0.** Protect every operation before introducing durable candidate records.

1. Prefer institutional sign-in if available. Otherwise use verified invitations with an established identity provider. Enrollment and DOB alone should not authorize ongoing access. Map identities to internal candidate IDs. Add logout, expiration, session rotation and account deactivation.
2. Use secure, HttpOnly, SameSite cookies, protect state-changing requests against CSRF, and enforce permission and ownership checks on the server. Bound login attempts and provider calls by account and source. Reject unauthenticated requests before parsing files or spending tokens. Follow [Flask security guidance](https://flask.palletsprojects.com/en/stable/web-security/) and [OWASP authorization guidance](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html).
3. Use same-origin `/api` URLs. Configure explicit development origins only where necessary. Standardize `success`, `message`, `data`, a stable error code and request ID. Validate types, lengths, persona, skill counts, answer size and content type. Make all API errors safe JSON, including 400, 401, 403, 413, 415, 422, 429 and 5xx.
4. Replace dynamic HTML interpolation with text nodes. Move inline handlers into modules to support a restrictive Content Security Policy. Test code snippets with angle brackets. Apply [OWASP text rendering guidance](https://cheatsheetseries.owasp.org/cheatsheets/Cross_Site_Scripting_Prevention_Cheat_Sheet.html).
5. Keep existing upload checks and add DOCX package validation, decompression limits, PDF page and text budgets, parsing time and memory limits, and cleanup. Isolate resource-intensive processing. Keep raw documents transient by default. See [OWASP file upload guidance](https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html).

**Exit** — Automated checks show anonymous requests are rejected, one synthetic candidate cannot read, modify or delete another's data, logout invalidates access and rejected uploads never reach Gemini. User text appears literally. Logs contain no credentials, application answers or resume excerpts.

### Phase 2 · Make every submitted answer recoverable

**Depends on Phase 1.** Move identity mappings, attempts and submissions to transactional storage.

1. Introduce schema migrations, foreign keys, uniqueness constraints and indexes for owner plus attempt date, attempt plus position, and submission status as needed. Dry-run roster migration, preserve leading zeros, validate dates and reconcile counts. Quarantine ambiguous legacy records. Never invent attempt boundaries or import the tracked workbook into production by default.
2. Create an explicit lifecycle from setup to active, submitted, awaiting evaluation and complete. Handle abandoned attempts and grading failures separately. Load the same ordered question set on refresh, including question one. Restore the last saved draft after reauthentication.
3. Persist the answer and any grading job atomically. Return success only after commit. On retry, return the previous receipt for an identical request and a conflict for incompatible changes. Keep the draft and offer retry on network or storage failure. Lock both Submit and Skip while pending.
4. Make New Session create a separate attempt. Offer resume, history and a distinct confirmed deletion flow with retention enforcement. Remove the `SKIPPED` text sentinel and track skip as an action. Remove the legacy JSON write path after reconciliation.

**Exit** — Two simultaneous submissions, a dropped response, a database failure and a process restart cannot produce duplicate answers or false confirmations. Two attempts by the same candidate produce separate reports. Starting again preserves both. A failed save leaves the candidate on the same question with their draft.

### Phase 3 · Restore interview quality and trustworthy feedback

**Depends on Phase 2.** Build one question and scoring pipeline with an explicit fallback.

1. Standardize types as theory and code or logic according to Phase 0. A suggested default is six theory and four code-reasoning items. Validate exactly ten unique, nonempty prompts with answer criteria, topic and difficulty. Reject malformed output before presenting it. Never send answer keys in an active attempt.
2. Use the local question banks as a reviewed fallback. Each of DBMS, DS, Java and Python has 200 records. Namespace IDs by subject. Java IDs 42 and 196 repeat a prompt. Java ID 1 is easy but worth ten points. Python ID 65 correctly expects an empty string, which must be distinguishable from missing data. Review factual accuracy and normalize weights before use. If coverage is insufficient, offer a clearly labeled general set or another topic.
3. Treat resume and answer content as untrusted data. Minimize identifying text before provider calls, extract relevant sections within a budget, check cited skills against the document, deduplicate case-insensitively and let candidates edit the list. Keep a manual path during outages. Explain when external processing occurs.
4. Implement one evaluation service using server-held references and a versioned rubric. Use deterministic checks where appropriate and validated structured feedback for open responses. Include earned points, maximum, evidence, missing concepts and one practical next step. Retire the unused substring grader after tests cover the replacement.
5. Proposed scoring rule for approval in Phase 0 — sum earned points over the possible points for the full set. Explicit skips earn zero. Show answer, skip and pending counts. Withhold the final percentage while any required evaluation is pending or unavailable. Never infer ability from feedback wording, lighting, voice or a missing device. Use one server report for screen and PDF.
6. Configure a reviewed model and test availability with synthetic data in staging. If discovery stays, handle pagination and stale cache entries. Pass credentials using the [Gemini REST header](https://ai.google.dev/gemini-api/docs/quickstart), bound requests and output size, limit retries to transient failures and surface service degradation. Preserve answers during provider outages.

**Exit** — Fixtures cover correct, partial, incorrect, empty, skipped, delayed and unavailable results. Ten skips yield zero under the proposed rule. Ten unavailable evaluations yield no score. Every report can be recomputed from stored criteria. Reviewers compare sample grades with independently marked answers across subjects and difficulty levels, recording disagreements and approving a tolerance before pilot use.

### Phase 4 · Complete the candidate experience

**Depends on Phases 1–3.** Make the complete journey usable by keyboard and on small screens.

- **Sign-in and setup.** Use one name, clear action labels and field-specific help. Show supported formats, size, scanned-document limitations and data use before upload. Replace clickable divs with labeled controls and radio buttons. Reset stale file status after an invalid replacement. Prevent concurrent uploads and ignore stale responses.
- **Instructions and interview.** Describe the actual question count, score policy, saving and optional dictation. Remove unsupported avatar and full-screen claims. Make typed answers the default, preserve code formatting and expose progress, save state and retry. Load questions independently of devices.
- **Media.** Ask separately for camera preview and speech, make read-aloud pausable, and explain any browser speech processing. Handle unavailable APIs, permission denial, silence, recognition errors and late transcripts. Stop media tracks and timers on exit. Replace “REC” and posture failure notices with accurate optional preview status.
- **Layout and access.** Stack panels on narrow displays, allow scrolling with the virtual keyboard, label icon buttons, announce errors, restore focus and respect reduced motion. Pause decorative canvas loops when hidden and resize them only when dimensions change.
- **Report.** Distinguish empty, loading, incomplete, unavailable and complete. Show feedback by skill, explain scoring, make prior reports easy to find and provide a clear next practice action. Ensure PDF export waits for final content, restores controls on failure and handles long code and page breaks.

**Exit** — A candidate completes, resumes and exports a ten-question attempt using only a keyboard and no camera or microphone. Check widths of 320, 375, 768 and 1280 px, 200% zoom, short screens, screen-reader navigation and reduced motion. Verify current Chrome, Edge, Firefox and Safari plus representative Android and iOS devices. Unsupported dictation must leave typing usable.

### Phase 5 · Prove the release in staging

**Depends on Phase 4.** Produce a repeatable release artifact and evidence for the pilot decision.

**In progress** — See the [staging procedure](docs/STAGING.md) and [local rehearsal results and open gates](docs/STAGING_EVIDENCE.md). Hosted validation and pilot approval remain outstanding.

1. Pin a supported runtime, separate test dependencies, build a minimal non-root Linux image and run Flask under a production WSGI server such as Gunicorn. Terminate TLS at a managed ingress, serve versioned static assets on the same origin, and keep the database private. Follow [Flask deployment guidance](https://flask.palletsprojects.com/en/stable/deploying/).
2. Separate development, staging and production secrets, databases, provider keys and quotas. Disable debug and reload. Validate configuration at startup. Align proxy, worker and provider timeouts and size limits. Use restrictive response headers, no-store for private responses, encrypted backups and least-privilege database roles.
3. Log request IDs, status, latency and sanitized error categories. Track save failures, unfinished attempts, grading backlog, provider timeouts, fallback share, usage per completed attempt and quota burn. Check liveness and database readiness independently of optional Gemini availability. Assign alert recipients and document response steps.
4. Run the validation matrix below, profile database queries and memory under concurrent document parsing, and measure AI costs separately. Tune connection pools and worker counts to actual host capacity. Scale web replicas only after shared state and concurrency tests pass.
5. Test migrations, restore a backup into an isolated environment, reconcile record counts and rehearse rollback to the previous build. Agree on acceptable downtime and maximum data loss before committing to a hosting plan.

**Suggested starting targets for discussion** — At 25 concurrent synthetic candidates for 15 minutes, with provider calls stubbed, aim for p95 below 500 ms for committed answer receipts and report reads, fewer than 1% unexpected server errors, and zero lost or duplicate accepted answers. Test a larger burst separately. Replace this load profile with expected cohort size and start-time distribution. Measure live provider latency, fallback rate and cost in a separate limited staging trial. These are proposed targets, not measured capacity or service guarantees.

**Exit** — Staging passes the approved test matrix and load profile. No unresolved critical safety or integrity defects remain. A tested restore, rollback, incident procedure, cost ceiling and release owner are recorded.

### Phase 6 · Pilot and controlled rollout

**Depends on Phase 5.** Deploy a verified build and expand access only after reviewing evidence.

1. **Preflight.** Record the release commit, artifact digest, schema version, rollback build and owner. Verify HTTPS, origin, secret injection, backup completion, migration compatibility, quota and alerts. Run backward-compatible migrations before switching traffic.
2. **Smoke test.** Use a designated synthetic account to sign in, select skills, generate questions, submit, skip, refresh, complete, inspect the report, export and log out. Check database receipts and logs without recording personal content.
3. **Pilot.** Invite a small consenting group. Compare attempted and completed interviews, save failures, scoring disputes, unsupported devices, provider latency and cost. Review participant feedback and fix blockers before expanding to the next cohort.
4. **Stop conditions.** Pause new attempts immediately for unauthorized access, lost accepted answers, incorrect scores or sensitive data in logs. Disable a failing provider path when safe local fallback is available. Pause expansion for sustained latency or budget breaches.
5. **Recovery.** Restrict affected functions, preserve evidence securely, route traffic to the last compatible image, and verify active attempts and outstanding grading jobs. Prefer a forward schema fix when rollback risks new writes. Restore from backup only after assessing and reconciling changes since that backup. Repeat smoke tests before resuming.

**Exit** — The pilot meets the approved thresholds, support ownership is clear, and product and engineering owners approve wider availability. Review errors and spend after the first day and week, then schedule regular restore drills, dependency updates and question-quality reviews.

## 6. Validation matrix

| Layer | Required coverage | Evidence to keep |
|---|---|---|
| Unit and content | DOB formats during migration, leading zeros, document boundaries, empty-string expected output, duplicate prompts, grading math and skip semantics | Automated test results and bank validation report |
| API and ownership | Valid and expired sessions, anonymous access, owner isolation, consistent response types, rate limits, invalid input and oversized uploads | Flask client tests with synthetic identities and provider spies |
| Persistence | Concurrent saves, response loss, retries, failed commits, separate attempts, migration reconciliation and deletion | Integration suite against disposable PostgreSQL |
| AI quality | Valid and malformed outputs, timeout, quota, unsupported model, missing skills, irrelevant prompts, repeated grading and rubric agreement | Versioned synthetic examples, human comparison and cost report |
| Browser and accessibility | Typed and voice paths, denied permissions, refresh, offline retry, keyboard and screen reader, long reports and failed PDF library load | Browser test recordings with synthetic data and manual device checklist |
| Release and operations | Clean build, dependency and secret checks, privacy review, load and endurance, alert delivery, backup restore and rollback | CI logs, staging measurements, restoration record and signed release decision |

**CI sequence** — On each change, run formatting and lint checks, unit and contract tests, question-bank validation, database integration tests and dependency and secret checks. Build once from the reviewed commit. In staging run browser scenarios, migration rehearsal and smoke tests against that same artifact. Keep paid provider checks separately authorized and budgeted. Do not use real resumes in CI.

## 7. Decisions and deferred scope

| Decision | Proposed default | Resolve by |
|---|---|---|
| Product purpose and branding | Interview Reviewer, private coaching, one consistent UI identity | Phase 0 |
| Identity and records | Institutional sign-in where available, synthetic dev data, minimal retention and a documented deletion policy | Phase 0 |
| Question and score policy | Ten items, six theory and four code-reasoning questions, explicit skips worth zero, withhold incomplete scores | Phase 0 |
| AI and devices | Manual skills always available, optional Gemini enrichment with disclosed processing, optional voice and camera | Phase 0 |
| Hosting and capacity | Managed Linux application hosting plus PostgreSQL, one origin and a limited pilot. Choose region, budget, peak cohort and recovery targets with the operator. | Before Phase 5 |

**P2 backlog** — Consider OCR for scanned resumes, multilingual speech, a reviewed question-authoring interface, practice recommendations over time and more topics after pilot feedback. Treat automated code execution as a separate isolated service project with its own security review. Avoid spending the first release on avatar animation, behavioral scoring or a framework rewrite.

**First work package after approval** — Begin Phase 0 with credential disposition and data classification. Then add offline regression cases for the missing evaluator, false save acknowledgment, duplicate submissions, anonymous ownership checks and report arithmetic. Use those cases to verify later fixes one phase at a time.
