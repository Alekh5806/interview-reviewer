# Candidate experience checks

## Run the browser suite

Run from the repository root with the project virtual environment. Playwright is an optional test dependency. Chrome and Edge use installed channels. Firefox and WebKit use Playwright builds. No Gemini key or real roster is needed.

```powershell
.\.venv\Scripts\python.exe -m pip install playwright==1.66.1
.\.venv\Scripts\python.exe -m playwright install firefox webkit
.\.venv\Scripts\python.exe -m tests.browser chrome
.\.venv\Scripts\python.exe -m tests.browser msedge
.\.venv\Scripts\python.exe -m tests.browser firefox
.\.venv\Scripts\python.exe -m tests.browser webkit
```

To include axe-core and save synthetic screenshots in an ignored directory, run the following commands. Supply only a trusted local copy of axe-core.

```powershell
npm.cmd install --prefix .cache/phase4-a11y --ignore-scripts --no-fund --no-audit axe-core@4.14.1
.\.venv\Scripts\python.exe -m tests.browser chrome --ai --camera --axe .cache/phase4-a11y/node_modules/axe-core/axe.min.js --screenshots .cache/redesign
```

The suite starts an isolated loopback Flask server with temporary SQLite storage, a synthetic roster and a fresh browser. It blocks external page requests. It exercises dark and light themes, system preference changes and reloads. Layout checks cover widths of 320, 375, 390, 430, 640, 768, 1024, 1280, 1366, 1440 and 1920 CSS pixels. The suite also checks reduced motion, a shorter mobile viewport, 200% root text size, keyboard focus and dialog cancellation. With `--axe`, it scans both palettes at 375 and 1440 pixels and checks the generation, grading and expanded review states.

The flow checks login errors, leading zeros, unsupported file types, a synthetic DOCX, network failures during upload and setup, retry, draft recovery, skipping, submitting, reviewing, ending, deleting and signing out. Local practice submits two incorrect answers and skips eight questions. The `--ai` fixture submits eight answers including partial credit and skips two. The tests simulate Gemini, speech synthesis and clipboard writes. They check one narration per question, pause and resume, opting out before an interview, and manual playback. The AI case also checks the language, highlighting, indentation, copied text and report snippet. Real backend grading must return 70 out of 100 and a pending score must remain hidden. Keep all sample content in the tests.

The operating system print dialog is stubbed. Chrome and Edge generate an A4 PDF through the browser and verify that all three breakdowns, the end of a long code answer and the last question survive pagination. The `--screenshots` directory also receives this synthetic PDF. Never use real accounts for screenshots.

## Automated interview checks

Use the following command for a synthetic AI interview and an on-device camera test with installed assets. The browser supplies a generated blank video stream. No camera hardware or live provider access is required. It simulates permission denial, tests camera shutdown on panel collapse and checks that typing remains available. When the browser lacks the camera API, the test checks the disabled state and keyboard fallback.

```powershell
.\.venv\Scripts\python.exe -m backend.install_vision
.\.venv\Scripts\python.exe -m tests.browser chrome --ai --camera
```

## Manual release checks

Record the app commit, operating system, browser version, input method, device and any failures for each run. Repeat after fixes. Use synthetic data only.

- In a desktop browser at actual 200% zoom, follow the full journey using Tab, Shift+Tab, Space, arrows and Enter. Verify the focus indicator and reading order, including Retry, the DOB visibility control and résumé consent. Confirm drafts and saved responses survive a dropped connection.
- With a screen reader, verify field descriptions, question count and topic, draft updates, validation errors, score availability, and the report heading hierarchy. Ensure controls have distinct names and there are no unexpected speech announcements.
- Use Safari on macOS and iOS and a representative Android browser. Check portrait and landscape views, the open software keyboard, text selection, long code, history and print preview. A WebKit run on Windows does not validate Safari or touch behavior.
- With a local English voice, start an interview and listen for one reading on the first question, the next question and a resumed draft. Ensure draft saves never restart audio. Try pause, resume, manual replay and turning off Auto-read. Start dictating while a question plays and check that narration stops. Verify the code panel scrolls horizontally on narrow screens and copying omits line numbers.
- With a test camera and microphone, grant and deny each permission separately. Try a disconnected device, silence, a paused reading and a tab switch. Confirm the camera indicator turns off on exit and late speech never changes another answer. Keep sensitive content out of browser speech services.
- Try image-only, oversize and invalid uploads after a successful import. Check that stale success text clears, an invalid replacement clears the receipt and prevents submission and the request uses the selected consent setting.
- Check no face, several faces, off-center position, distance, a normal blink and extended eye closure. Try each movement direction and interrupt a challenge by leaving the frame. Verify that no camera results appear in the saved report.
- Test hosted sign-in and Gemini separately in staging using approved test accounts and the [grading validation procedure](GRADING_VALIDATION.md). Inspect a complete report in the native print dialog. Verify line wrapping and page breaks, cancel the dialog and confirm the controls still work.
