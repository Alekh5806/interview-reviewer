# Phase 5 verification record

**2 January 2027 · Hold before pilot.** The candidate is a local working tree on `feature/staging-readiness` based on `661bc22`. No public service was deployed. Use the [runbook](STAGING.md) to reproduce these checks.

## Which version passed

[GitHub Actions run 53264802928](https://github.com/Alekh5806/interview-reviewer/actions/runs/53264802928) succeeded on Linux for `661bc22`. It covered the earlier Gunicorn image, PostgreSQL, TLS checks, a source rollback and a Chromium browser flow. No image was retained. The Alpine image, final image scan, two-image rollback, data exclusions and new quota changes below need a fresh Linux run. Docker and WSL were unavailable on the development machine.

## Local checks

| Check | Observed result |
| --- | --- |
| Python 3.14.2 on Windows | 58 tests passed, including private-file guards and synthetic local sign-in. |
| PostgreSQL 18 | 42 integration tests passed on a disposable cluster. The suite includes cases also exercised with SQLite. |
| Frontend | 18 Node tests passed. Chrome 159 and Playwright WebKit 27.2 exercised versioned assets, simulated AI, keyboard navigation, report, layout and axe checks. Chrome used a synthetic camera stream. No real microphone or camera access. |
| Hosted configuration | Temporary PostgreSQL server certificate verified over TLS. Liveness returned 200, readiness 503 before migration and 200 afterward. |
| Version switching | HTTP requests on loopback with a restricted database role went from candidate to `661bc22` and back. A synthetic session survived, a saved draft matched, replay returned the original receipt and the completed report matched. Ten submissions remained. No real identity provider was contacted. |
| Recovery | Encrypted a small synthetic custom dump with an ephemeral key. Restored it into a separate database and compared all rows across eight tables after migration. Phase 4 source `a3cfc00` read the report and replayed a receipt without changing durable rows. Two restore steps took 0.148 s and 0.435 s, excluding provisioning, backup, verification and traffic switching. |
| Provider controls | Concurrent clients respected a shared test limit of four calls. The counter reset at UTC midnight. Retrying a timed-out request required a new reservation. A local cap prevented network access after exhaustion and preserved grading retries. All provider responses were simulated. |
| Dependencies | Linux Python 3.14 binary wheels resolved for x86-64 musl in a dry run. pip-audit reported no known advisories for the pinned hosted requirements. pip check, Ruff, workflow syntax validation and Git whitespace checks passed. |

## Open risks

- **Public repository.** The roster and legacy history were still tracked on public `main` at review. The candidate removes both from version control and preserves the local copies. A counts-only audit found four roster rows, none eligible for import, and zero historical answers. Treat the roster as private pending review. Excluding these paths from the new commit leaves older branches, commits and copies accessible. Coordinate [sensitive data removal](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository) with the owner before any history changes.
- **Credentials.** Gitleaks found two Google API key occurrences in a historical revision. The configured local key differs from the flagged material. That comparison cannot prove the old credentials were revoked. Current scans of backend, frontend, tests, docs, deployment and workflow directories had no matches. Verify [credential retirement and usage](https://docs.cloud.google.com/docs/security/compromised-credentials) in the provider account. Keep values out of the evidence record.
- **Container.** Grype 0.124.0 reported two critical and 76 high matches for the previous Debian base. The replacement Alpine base before package updates had zero critical and 18 high matches, including 12 with fixes. The Dockerfile requires patched BusyBox and SQLite packages. CI must check the actual final image, confirm its ID, block critical and fixable high findings and review residual risks. Base scans alone cannot clear a release.

## Concurrency measurements

Each simulated candidate used a separate authenticated WSGI client and the same eight-connection pool against a disposable PostgreSQL cluster. Each ten-question interview included ten draft writes, ten committed answers, an identical retry of the first receipt, ten grading requests and one final report. The test compared each persisted question, interview, request ID, answer and receipt time with the acknowledged response. All calls had to succeed. Only the two parser checks used real files, one synthetic PDF and one DOCX.

| Workload | Interviews | Answers | Retried receipts | Draft p95 | Submit p95 | Report p95 | Unexpected errors |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 25 clients over 901.1 seconds | 250 | 2,500 | 250 | 38.44 ms | 43.84 ms | 74.89 ms | 0 |
| 50-client burst over 3.9 seconds | 50 | 500 | 50 | 133.39 ms | 116.81 ms | 130.51 ms | 0 |
| 25-client follow-up over 4.6 seconds | 25 | 250 | 25 | 129.22 ms | 152.65 ms | 137.48 ms | 0 |
| 25-client final local check over 1.9 seconds | 25 | 250 | 25 | 50.05 ms | 66.28 ms | 54.47 ms | 0 |

No accepted answers were lost, altered or duplicated. On the paced run, p95 SQL execution time was 20.97 ms per submission and 11.72 ms per report, with at most 11 and 4 application statements respectively. These counters exclude connection checks and transaction control. Sampled peak app RSS was 99.8 MiB and combined parser RSS was 97.8 MiB. The 50-client burst measured 100.3 MiB and 120.9 MiB respectively. Sampling was every 50 ms and these are separate peaks. Use the parser limits when sizing for large files.

The paced run and 50-client burst were taken during earlier Phase 5 development. The two shorter runs were taken before and after the grading retry adjustment. Elapsed time varies with machine load. These runs do not isolate the effect of the code change. None of these measurements include Gunicorn, managed ingress, WAN latency, real provider processing, production logging volume or sign-in traffic. Gemini was simulated. Personal résumés and existing databases were excluded. The proposed p95 and integrity targets passed **locally**. Repeat on the final image in staging.

## Remaining release decisions

| Gate | Evidence still needed |
| --- | --- |
| Credentials and personal data | Confirm old key revocation, usage review, privacy assessment, repository access restrictions and authorized cleanup of public branches and history. |
| Deployment triggers | Check Cloudflare production and preview branch rules before pushing. No dashboard settings were verified or changed. |
| Hosting | Name the release owner, region, expected cohort and budget. Provision private PostgreSQL, HTTPS ingress, staging-only credentials and test accounts. |
| Artifact | Record a successful new Linux run, candidate scan, retained checksum, private registry digest and previous known-good digest. Verify the traffic switch. |
| Hosted validation | Exercise real institutional sign-in, approved AI calls, independent [grading calibration](GRADING_VALIDATION.md), quota alerts and measured cost per completed interview. Record both the daily request limit and approved spend. |
| Recovery and operations | Agree on recovery time and data-loss targets. Restore an encrypted managed backup, verify rollback with deployed images and confirm test alerts reach named responders. |
| Candidate acceptance | Complete real mobile, Safari, assistive technology and hardware checks from the [candidate checklist](CANDIDATE_CHECKS.md). Run the agreed load and failure profile against staging. |

Record approvals and evidence references without secrets. Phase 6 requires a separate pilot decision.
