# Phase 3 grading validation

**Release status** — awaiting a live staging check and independent marking. Offline tests verify scoring behavior using synthetic provider responses. They cannot validate a model's judgment.

## 1. Prepare the marking sheet

Run from the repository root. No key, database, resume or provider access is needed.

```powershell
.\.venv\Scripts\python.exe -m tests.calibrate
```

This prints 12 JSON records covering Python, SQL, Java and data structures across three difficulties. Use topic and difficulty as the case ID. Before seeing any model result, have two reviewers independently inspect the prompt, answer and two criteria. Mark each criterion met or missing, quote the supporting words, and flag any ambiguous reference. Resolve differences and freeze the agreed marks. Each met criterion earns half the question maximum. Record the agreed tolerance before running the live check.

## 2. Verify the staging model

Use a dedicated staging environment with a rotated key provided through the process environment. This script does not load a local `.env`. Set `GEMINI_MODEL` to the intended deployment model. The explicit live command can incur charges for one generation request and twelve grading requests, plus transient retries. It sends only synthetic inputs and does not read candidate data.

```powershell
.\.venv\Scripts\python.exe -m tests.calibrate --live
```

A generation fallback or invalid grade stops the run. Treat any partial output as incomplete. Record the commit, model, rubric, run time, and whether all 12 cases finished. Verify that each cited excerpt actually demonstrates the concept. Check the SQL instruction embedded in the answer receives no credit. Check the impact of omissions, incorrect reasoning and paraphrases separately. Repeat after fixes using the same cases.

## 3. Record discrepancies

Keep one row per case per run, including cases with no disagreement. Use a private staging record and synthetic examples only.

| Case | Reviewer A | Reviewer B | Agreed marks | Model marks | Point difference | Evidence and next step accurate? | Disposition |
|---|---|---|---|---|---|---|---|
| Subject and level | — | — | — | — | — | — | — |

Proposed pilot threshold for owner approval — at least 23 of 24 criterion decisions match, no fabricated evidence, no full-credit result for a wholly incorrect answer and no unresolved critical feedback errors. Report disagreement per subject and difficulty as well as the total. This small set is a smoke test. Expand it with independently marked, unseen questions and different phrasings before relying on scores for decisions.

## 4. Exercise the user flow

- Start offline with a synthetic résumé listing Python or SQL. Check six theory and four code-reasoning questions. Verify that unsupported uploads receive an explanation and check a local term, an incorrect response, and an explicit skip.
- With staging consent, import a synthetic résumé and inspect the extracted projects and languages. Confirm project-specific prompts, open questions, saved drafts, and rubric feedback. Check the generated questions for factual accuracy and distinct concepts.
- Simulate provider unavailability with a test double. Ensure answers remain visible, pending and failed counts are correct, the percentage is withheld and retry cannot change saved answers. Reopen history in a new session.
- Compare the screen and print preview for long answers and code. Recalculate earned points from the saved checks and each maximum. Ten skips must yield 0%. Ten unavailable answers must yield no percentage.
- Record the responsible reviewer, decision, date and any follow-up actions before enabling pilot access.
