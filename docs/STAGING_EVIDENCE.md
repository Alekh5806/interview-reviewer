# Phase 5 verification record

**2 January 2027 · Hold before pilot.** Local development evidence for `feature/staging-readiness` based on `a3cfc00`. No public service was deployed. Use the [runbook](STAGING.md) to reproduce these checks and record the eventual hosted decision.

## Local checks

| Check | Observed result |
| --- | --- |
| Python 3.14.2 on Windows | 51 tests passed. The synthetic multipart cleanup warning was resolved. |
| PostgreSQL 18 | 34 integration tests passed on a disposable cluster. |
| Frontend | 18 Node tests passed. Chrome and Edge 159 passed the versioned browser flow including keyboard, layout, PDF and axe checks. Chrome used a synthetic camera stream. No real microphone or camera access. |
| Hosted configuration | Temporary PostgreSQL certificate verified over TLS. Liveness returned 200, readiness 503 before migration and 200 afterward. Tested Flask directly on Windows. |
| Recovery | One synthetic interview completed using restricted web grants. Restored a PostgreSQL custom dump to a different database, applied the migration command twice and compared every row across eight tables. Prior source `a3cfc00` read the report and replayed a receipt without changing durable rows. Two tiny test restores took 0.26 s and 0.15 s. These timings exclude provisioning, backup, verification and traffic switching. |
| Supply chain | Linux Python 3.14 wheel resolution succeeded in a Windows dry run. pip-audit reported no known advisories for the pinned hosted requirements. pip check, Ruff, workflow syntax validation and Git whitespace checks passed. The image and its OS packages still require Linux CI. |
| Credentials | Gitleaks scanned 61 historical commits and flagged two Google API key occurrences in `5c9b98f`. No matches in current backend, frontend, tests, docs, deployment and workflow directories. Revocation has not been confirmed. No key values are stored in this report. |

## Concurrency measurements

Each simulated candidate used a separate authenticated WSGI client and the same eight-connection pool against a disposable PostgreSQL cluster. Each ten-question interview included ten draft writes, ten committed answers, an identical retry of the first receipt, ten grading requests and one final report. The test compared each persisted question, interview, request ID, answer and receipt time with the acknowledged response. All calls had to succeed. Only the two parser checks used real files, one synthetic PDF and one DOCX.

| Workload | Interviews | Answers | Retried receipts | Draft p95 | Submit p95 | Report p95 | Unexpected errors |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 25 clients over 901.1 seconds | 250 | 2,500 | 250 | 38.44 ms | 43.84 ms | 74.89 ms | 0 |
| 50-client burst over 3.9 seconds | 50 | 500 | 50 | 133.39 ms | 116.81 ms | 130.51 ms | 0 |

No accepted answers were lost, altered or duplicated. On the paced run, p95 SQL execution time was 20.97 ms per submission and 11.72 ms per report, with at most 11 and 4 application statements respectively. These counters exclude connection checks and transaction control. Sampled peak app RSS was 99.8 MiB and combined parser RSS was 97.8 MiB. The burst measured 100.3 MiB and 120.9 MiB respectively. Sampling was every 50 ms and these are separate peaks. Use the parser limits when sizing for large files.

The paced run started during Phase 5 development after pooling was implemented. The later burst included the operations hooks. Neither result includes Gunicorn, managed ingress, WAN latency, real provider processing, production logging volume or sign-in traffic. Gemini was simulated. Personal résumés and existing databases were excluded. The proposed p95 and integrity targets passed **locally**. Repeat on the final image in staging.

## Remaining release decisions

| Gate | Evidence still needed |
| --- | --- |
| Credentials and personal data | Provider-side revocation and usage review, access audit and permission to retain or remove the tracked roster and legacy history. |
| Hosting | Named release owner, region, cohort and budget, private PostgreSQL provisioning, HTTPS and ingress settings, review of external deployment triggers. |
| Artifact | Successful Linux workflow run, image ID, private registry digest, image scan, verified prior digest and tested traffic switch. Docker and WSL were unavailable on the development machine. |
| Hosted validation | Real institutional sign-in, restricted trial account, grading calibration, approved AI cost ceiling, provider quota alerts and measured cost per completed interview. |
| Recovery and operations | Encrypted managed backup, agreed recovery time and data-loss targets, timed restore, rollback with actual images and confirmed alert delivery to named responders. |
| Candidate acceptance | Real mobile devices, Safari, assistive technology and hardware checks from the [candidate checklist](CANDIDATE_CHECKS.md). Re-run the agreed load and failure profile against staging. |

Record approvals and evidence references without secrets. Phase 6 requires a separate pilot decision.
