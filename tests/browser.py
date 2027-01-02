"""Optional real-browser checks with a temporary roster, local DB and no external requests."""
import argparse
import io
import logging
from pathlib import Path
from threading import Thread

from playwright.sync_api import expect, sync_playwright
from pypdf import PdfReader
from docx import Document
from werkzeug.serving import make_server

from backend.app import create_app
from backend.bundle import build
from tests.test_phase1 import LocalApp


# Private test fixtures. The provider double returns evidence, never points.
EXAMPLES = [
    ("Projects", "medium", "How would you prevent duplicate job execution in the Atlas scheduler?",
     "Use a unique key for the job and its scheduled time.", "Claim the key in an atomic transaction."),
    ("Projects", "easy", "What would you log to diagnose a missed run in Atlas?",
     "Log the job ID and schedule.", "Record when the worker claimed it."),
    ("Experience", "medium", "When would you stream events with a generator in your internal tools?",
     "Use a generator for a large log.", "It yields one event at a time."),
    ("SQL", "hard", "How would you investigate a slow query on the jobs table?",
     "Inspect the execution plan.", "Compare row estimates with actual counts."),
    ("Python", "easy", "How would you group jobs by priority?",
     "Use a dictionary keyed by priority.", "Store a list of jobs at each key."),
    ("SQL", "medium", "What does an index cost on a busy table?",
     "It uses storage.", "It adds work to every affected write."),
    ("Python", "hard", "Why can tasks share state across calls?",
     "The default list is created once.", "Use None and create a fresh list in the function."),
    ("SQL", "medium", "Which rows are counted by this query?",
     "It counts non-null timestamps.", "Unfinished jobs with null timestamps are excluded."),
    ("Python", "easy", "What does this expression return?",
     "It returns two.", "Sets remove duplicate values."),
    ("SQL", "hard", "Explain the effect of this query.",
     "It locks selected rows for update.", "It skips rows already locked by another transaction.")
]


def synthetic(instruction, data, schema, tokens):
    if "criteria" in data:
        checks = [{"met": part in data["answer"], "quote": part if part in data["answer"] else ""}
                  for part in data["criteria"]]
        return {"checks": checks, "nextStep": "Test your explanation with a concrete example."}
    assert "Atlas" in data["projects"]
    rows = [dict(topic=topic, difficulty=level, question=question, answer=first + " " + second,
                 criteria=[first, second]) for topic, level, question, first, second in EXAMPLES]
    rows[6].update(language="python", codeLines=["def enqueue(job, queue=[]):", "    queue.append(job)", "    return queue"])
    rows[7].update(language="sql", codeLines=["SELECT COUNT(finished_at)", "FROM jobs;"])
    rows[8].update(language="python", codeLines=["len(set([1, 2, 1]))"])
    rows[9].update(language="sql", codeLines=["SELECT * FROM jobs", "FOR UPDATE SKIP LOCKED;"])
    return dict(projects=rows[:2], experience=rows[2:3], theory=rows[3:6], code=rows[6:])


def exercise(browser, url, screenshots, pdf, axe, ai, camera):
    page = browser.new_page(viewport={"width": 1280, "height": 800}, reduced_motion="reduce")
    page.set_default_timeout(6000)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def restrict(route):
        if route.request.url.startswith(url + "/"):
            route.continue_()
        else:
            errors.append("Unexpected external request")
            route.abort()

    page.route("**/*", restrict)
    page.add_init_script("""
        window.spoken = [];
        Object.defineProperty(navigator, 'clipboard', {value: {
            async writeText(text) { window.copied = text; }
        }});
        Object.defineProperty(window, 'SpeechSynthesisUtterance', {value: class {
            constructor(text) { this.text = text; }
        }});
        Object.defineProperty(window, 'speechSynthesis', {value: {
            speak(item) { window.spoken.push(item.text); item.onstart(); },
            pause() {}, resume() {}, cancel() {}
        }});
        window.deviceRequests = 0;
        if (navigator.mediaDevices) navigator.mediaDevices.getUserMedia = () => {
            window.deviceRequests++;
            return Promise.reject(new Error('Unexpected device request'));
        };
        window.print = () => { window.printRequested = true; };
    """)

    def theme(choice):
        page.locator("#appearance").click()
        page.locator(f"#themes button[data-theme={choice}]").click()
        if choice != "system":
            expect(page.locator("html")).to_have_attribute("data-theme", choice)

    def audit(name):
        if not axe:
            return
        page.evaluate(axe.read_text(encoding="utf8") + "\n;void 0;")
        violations = page.evaluate("""async () => (await axe.run()).violations.map(v =>
            [v.id, v.nodes.map(n => [n.target, n.failureSummary])])""")
        assert not violations, (name, violations)

    def check(name):
        expect(page.locator("h1")).to_be_visible()
        page.evaluate("document.fonts.ready")
        page.evaluate("window.savedFocus = document.activeElement")
        for palette in ("dark", "light"):
            theme(palette)
            page.evaluate("document.activeElement.blur()")
            for width, height in [(320, 550), (375, 640), (390, 844), (430, 932), (640, 400), (768, 900),
                                  (1024, 768), (1280, 800), (1366, 768), (1440, 960), (1920, 1080)]:
                page.set_viewport_size({"width": width, "height": height})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (name, width, palette)
                assert page.evaluate("""() => [...document.querySelectorAll('button, .btn, h1, .field, .actions')]
                    .every(n => n.offsetWidth === 0 || n.scrollWidth <= n.clientWidth + 1)"""), (name, width, palette, "clipping")
                if screenshots and width in (375, 768, 1280, 1440):
                    suffix = "-light" if palette == "light" else ""
                    page.evaluate("window.scrollTo(0,0)")
                    page.screenshot(path=screenshots / f"{name}-{width}{suffix}.png", full_page=True)
                if width == 375 and name not in ("login", "interview"):
                    page.locator("#menu").click()
                    expect(page.locator("#account")).to_be_visible()
                    page.keyboard.press("Escape")
                    expect(page.locator("#menu")).to_be_focused()
                if width in (375, 1440):
                    audit((name, width, palette))
            page.set_viewport_size({"width": 1280, "height": 800})
            page.evaluate("document.documentElement.style.fontSize = '200%'")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (name, "200% text")
            page.evaluate("document.documentElement.style.fontSize = ''")
        theme("dark")
        page.evaluate("window.savedFocus.focus()")
        assert not errors, errors

    def tab_to(selector):
        target = page.locator(selector)
        expect(target).to_be_visible()
        expect(target).to_be_enabled()
        chain = []
        for step in range(20):
            if target.evaluate("el => el === document.activeElement"):
                return
            chain.append(page.evaluate("document.activeElement.id || document.activeElement.tagName"))
            key = "Shift+Tab" if selector == "#pause" else "Tab"
            if selector == "#list a" and step >= 10:
                key = "Alt+Tab"
            page.keyboard.press(key)
        raise AssertionError(f"Cannot tab to {selector} via {chain}")

    def activate(selector):
        tab_to(selector)
        page.keyboard.press("Enter")

    page.goto(url + "/login.html")
    expect(page.locator("#loginForm")).to_be_visible()
    theme("system")
    page.emulate_media(color_scheme="light")
    expect(page.locator("html")).to_have_attribute("data-theme", "light")
    theme("light")
    page.reload()
    expect(page.locator("html")).to_have_attribute("data-theme", "light")
    expect(page.locator("#loginForm")).to_be_visible()
    check("login")
    page.emulate_media(reduced_motion="no-preference")
    page.locator("#nextSample").click()
    expect(page.locator("#sampleTopic")).to_have_text("Python")
    page.locator("#previousSample").click()
    page.emulate_media(reduced_motion="reduce")
    page.locator("#enrollment").fill("001")
    page.locator("#dob").fill("01012001")
    page.locator("#reveal").click()
    expect(page.locator("#dob")).to_have_attribute("type", "text")
    page.locator("#reveal").click()
    page.locator("#loginBtn").click()
    expect(page.locator("#error-msg")).to_be_visible()
    page.locator("#enrollment").fill("")
    page.locator("#dob").fill("")
    page.locator("#appearance").focus()
    tab_to("#enrollment")
    page.keyboard.type("001")
    tab_to("#dob")
    page.keyboard.type("01012000")
    activate("#loginBtn")
    tab_to("#importResume")
    check("selection")
    page.locator("#fileInput").set_input_files({"name": "empty.txt", "mimeType": "text/plain", "buffer": b"bad"})
    expect(page.locator("#uploadError")).to_contain_text("PDF")
    expect(page.locator("#submitBtn")).to_be_disabled()
    page.locator("#importResume").focus()
    with page.expect_file_chooser() as picker:
        activate("#importResume")
    sample = Document()
    sample.add_paragraph("Languages: Python")
    sample.add_paragraph("Skills: SQL, Flask, PostgreSQL")
    sample.add_paragraph("Experience: Built internal tools for a platform team")
    sample.add_paragraph("Projects: Atlas scheduler in Python")
    content = io.BytesIO()
    sample.save(content)
    upload = {"name": "sample.docx", "mimeType": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
              "buffer": content.getvalue()}
    page.route("**/api/parse-resume", lambda route: route.abort(), times=1)
    picker.value.set_files(upload)
    expect(page.locator("#uploadError")).to_contain_text("Connection lost")
    page.locator("#fileInput").set_input_files(upload)
    expect(page.locator("#profile")).to_be_visible(timeout=15000)
    expect(page.locator("#topics")).to_contain_text("Projects")
    if ai:
        expect(page.locator("#submitBtn")).to_be_disabled()
        tab_to("#useAI")
        page.keyboard.press("Space")
    check("review")
    pending = []
    page.route("**/api/attempts", lambda route: pending.append(route), times=1)
    activate("#submitBtn")
    expect(page.locator("#generation")).to_be_visible()
    expect(page.locator("#step3")).to_have_attribute("aria-current", "step")
    expect(page.locator("#submitBtn")).to_be_disabled()
    audit("generation")
    if screenshots:
        page.screenshot(path=screenshots / "generating.png", full_page=True)
    assert len(pending) == 1
    pending[0].abort()
    expect(page.locator("#uploadError")).to_contain_text("Connection lost")
    expect(page.locator("#step2")).to_have_attribute("aria-current", "step")
    expect(page.locator("#submitBtn")).to_be_enabled()
    page.locator("#submitBtn").focus()
    activate("#submitBtn")
    tab_to("#begin")
    expect(page.locator("#autoRead")).to_be_checked()
    check("instruction")
    activate("#begin")
    expect(page.locator("#qCount")).to_have_text("Question 1 of 10")
    if ai:
        expect(page.locator("#qDisplay")).to_contain_text("Atlas")
    assert page.evaluate("window.spoken") == [page.locator("#qDisplay").text_content()]
    page.locator("#read").click()
    expect(page.locator("#read")).to_have_text("Resume reading")
    page.locator("#read").click()
    expect(page.locator("#read")).to_have_text("Pause reading")
    check("interview")
    assert page.evaluate("window.deviceRequests === 0")
    page.set_viewport_size({"width": 375, "height": 600})
    page.reload()
    expect(page.locator("#qCount")).to_have_text("Question 1 of 10")
    expect(page.locator("#cameraPanel")).to_be_hidden()
    if screenshots:
        page.screenshot(path=screenshots / "mobile-studio.png", full_page=True)
    page.set_viewport_size({"width": 375, "height": 344})
    page.locator("#ansInput").focus()
    expect(page.locator("#ansInput")).to_be_in_viewport()
    page.locator("#submitBtn").scroll_into_view_if_needed()
    expect(page.locator("#submitBtn")).to_be_in_viewport()
    page.locator("#coachToggle").click()
    expect(page.locator("#cameraPanel")).to_be_visible()
    page.set_viewport_size({"width": 1280, "height": 800})
    if camera and not page.evaluate("Boolean(navigator.mediaDevices?.getUserMedia)"):
        expect(page.locator("#camera")).to_be_disabled()
        expect(page.locator("#cameraStatus")).to_contain_text("unavailable")
        print("Camera API unavailable. Verified keyboard-only fallback.", flush=True)
    elif camera:
        page.evaluate("""() => {
            navigator.mediaDevices.getUserMedia = () => Promise.reject(new DOMException('denied', 'NotAllowedError'));
        }""")
        page.locator("#camera").click()
        expect(page.locator("#cameraStatus")).to_contain_text("denied")
        expect(page.locator("#ansInput")).to_be_editable()
        # A generated canvas stream exercises the real worker with zero hardware permissions.
        page.evaluate("""() => {
            navigator.mediaDevices.getUserMedia = async options => {
                if (options.audio || !options.video) throw Error('Video only');
                const c = document.createElement('canvas');
                c.width = 480; c.height = 360;
                const ctx = c.getContext('2d');
                window.interval = setInterval(() => {
                    ctx.fillStyle = '#18433A';
                    ctx.fillRect(0, 0, 480, 360);
                }, 80);
                window.testStream = c.captureStream(10);
                return window.testStream;
            };
        }""")
        activate("#camera")
        expect(page.locator("#faceCheck")).to_have_text("No face detected", timeout=20000)
        page.locator("#coachToggle").click()
        expect(page.locator("#cameraPanel")).to_be_hidden()
        assert page.evaluate("window.testStream.getVideoTracks()[0].readyState === 'ended'")
        page.evaluate("clearInterval(window.interval)")
        page.locator("#coachToggle").click()
        page.locator("#camera").click()
        expect(page.locator("#live")).to_have_text("Live")
        page.locator("#camera").click()
        assert page.evaluate("window.testStream.getVideoTracks()[0].readyState === 'ended'")
        page.evaluate("clearInterval(window.interval)")
    tab_to("#ansInput")
    code = "\n".join(EXAMPLES[0][-2:]) if ai else "if a < b:\n    return True"
    page.keyboard.insert_text(code)
    expect(page.locator("#saveState")).to_have_text("Draft saved")
    assert page.evaluate("window.spoken") == [page.locator("#qDisplay").text_content()]
    activate("#pause")
    tab_to("#list a")
    check("history")
    activate("#list a")
    expect(page.locator("#ansInput")).to_have_value(code)
    grading_requests = []
    page.route("**/grade", lambda route: grading_requests.append(route), times=1)
    answered = 8 if ai else 2
    for index in range(1, 11):
        expect(page.locator("#qCount")).to_have_text(f"Question {index} of 10")
        spoken = page.evaluate("window.spoken")
        assert len(spoken) == index and spoken[-1] == page.locator("#qDisplay").text_content()
        if index == 2:
            tab_to("#ansInput")
            page.keyboard.insert_text("line\n" * 210 + "a" * 410 + "\nEND_OF_CODE")
        elif 3 <= index <= answered:
            if index == 7:
                expect(page.locator("#codeLanguage")).to_have_text("Python")
                sample = page.locator("#codeSamples pre code")
                assert sample.text_content() == "def enqueue(job, queue=[]):\n    queue.append(job)\n    return queue"
                assert spoken[-1] == "Why can tasks share state across calls?"
                expect(sample.locator(".keyword").first).to_have_text("def")
                page.locator("#copy").click()
                assert page.evaluate("window.copied") == sample.text_content()
                check("code")
            tab_to("#ansInput")
            parts = EXAMPLES[index - 1][-2:]
            page.keyboard.insert_text(parts[0] if index == 8 else " ".join(parts))
        activate("#submitBtn" if index <= answered else "#skipBtn")
        if index > answered:
            dialog = page.get_by_role("dialog")
            expect(dialog).to_be_visible()
            if index == answered + 1:
                page.keyboard.press("Escape")
                expect(page.locator("#skipBtn")).to_be_focused()
                activate("#skipBtn")
            expect(dialog.get_by_role("button", name="Cancel")).to_be_focused()
            page.keyboard.press("Tab")
            page.keyboard.press("Enter")
    expect(page.locator("#reportState")).to_have_text("Grading in progress")
    expect(page.locator("#score")).to_have_text("—")
    expect(page.locator(".dock-btn").last).to_be_disabled()
    audit("grading")
    if screenshots:
        page.screenshot(path=screenshots / "grading.png", full_page=True)
    assert len(grading_requests) == 1
    grading_requests[0].continue_()
    score = "70%" if ai else "0%"
    expect(page.locator("#score")).to_have_text(score, timeout=15000)
    expect(page.locator(".audit-card")).to_have_count(10)
    expect(page.locator("#skillScores .skill")).to_have_count(4 if ai else 2)
    if ai:
        expect(page.locator("#skillScores")).to_contain_text("10 / 15 pts")
        expect(page.locator("#points")).to_contain_text("70 of 100")
    check("report")
    page.locator("#byType").click()
    expect(page.locator("#formatScores")).to_contain_text("Code reasoning")
    page.locator("#byDifficulty").click()
    expect(page.locator("#levelScores")).to_be_visible()
    page.locator("#expand").click()
    expect(page.locator(".review-body").last).to_be_visible()
    if ai:
        expect(page.locator(".question-text pre code").first).to_contain_text("queue.append(job)")
    page.locator("#expand").click()
    expect(page.locator(".review-body").last).to_be_hidden()
    page.locator(".toggle").first.click()
    expect(page.locator(".review-body").first).to_be_visible()
    audit("open answer")
    if screenshots:
        page.evaluate("window.scrollTo(0,0)")
        page.screenshot(path=screenshots / "feedback.png", full_page=True)
    page.locator(".dock-btn").last.focus()
    activate(".dock-btn:last-child")
    assert page.evaluate("window.printRequested")
    if pdf:
        export = page.pdf(format="A4")
        if screenshots:
            (screenshots / "sample-report.pdf").write_bytes(export)
        document = PdfReader(io.BytesIO(export))
        contents = " ".join(part.extract_text() for part in document.pages)
        assert "END_OF_CODE" in contents and "QUESTION 10" in contents, contents[-500:]
        assert "New interview" not in contents
        assert "Question formats" in contents and "Difficulty" in contents
    # A second independent setup exercises ending early and refreshing the list.
    page.locator(".dock-btn").first.click()
    expect(page.locator("#importResume")).to_be_enabled()
    page.locator("#fileInput").set_input_files(upload)
    expect(page.locator("#profile")).to_be_visible(timeout=15000)
    if ai:
        expect(page.locator("#useAI")).not_to_be_checked()
        page.locator("#useAI").check()
        page.route("**/api/attempts", lambda route: route.fulfill(status=503, json={
            "code": "generation_quota", "success": False, "message": "Gemini reached a quota limit."
        }), times=1)
        page.locator("#submitBtn").click()
        expect(page.locator("#uploadError")).to_contain_text("quota")
        expect(page.locator("#profile")).to_be_visible()
        audit("generation recovery")
        page.locator("#localBtn").click()
        expect(page.locator("#format")).to_contain_text("Local grading")
    else:
        page.locator("#submitBtn").click()
    expect(page.locator("#begin")).to_be_enabled()
    page.locator("#autoRead").uncheck()
    page.locator("#begin").click()
    expect(page.locator("#qCount")).to_have_text("Question 1 of 10")
    expect(page.locator("#autoRead")).not_to_be_checked()
    assert page.evaluate("window.spoken") == []
    page.locator("#read").click()
    assert page.evaluate("window.spoken") == [page.locator("#qDisplay").text_content()]
    page.locator("#pause").click()
    expect(page.locator("#list")).to_contain_text(score)
    expect(page.locator("#list article")).to_have_count(2)
    page.get_by_role("button", name="End early").click()
    page.get_by_role("dialog").get_by_role("button", name="End early").click()
    expect(page.locator("#list")).to_contain_text("Ended early")
    expect(page.locator("#list")).to_contain_text(score)
    if screenshots:
        page.screenshot(path=screenshots / "history-multiple.png", full_page=True)
    page.locator("#list article").filter(has_text="Ended early").locator(".delete").click()
    page.get_by_role("dialog").get_by_role("button", name="Delete").click()
    expect(page.locator("#list article")).to_have_count(1)
    expect(page.locator("#list")).to_contain_text(score)
    if screenshots:
        page.screenshot(path=screenshots / "history-completed.png", full_page=True)
    page.locator(".delete").click()
    page.keyboard.press("Escape")
    expect(page.locator(".delete")).to_be_focused()
    page.locator(".delete").click()
    page.get_by_role("dialog").get_by_role("button", name="Delete").click()
    expect(page.locator("#empty")).to_be_visible()
    check("empty")
    page.locator(".sign-out").click()
    expect(page.locator("#loginForm")).to_be_visible()
    assert not errors, errors
    page.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("browser", choices=["chrome", "msedge", "chromium", "firefox", "webkit"])
    release = parser.add_mutually_exclusive_group()
    release.add_argument("--bundle", action="store_true", help="Build and serve versioned release assets")
    release.add_argument("--release-dir", type=Path, help="Serve the frontend copied from the tested image")
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument("--ai", action="store_true", help="Stub the AI provider with synthetic results")
    parser.add_argument("--camera", action="store_true", help="Exercise installed assets with a blank video stream")
    parser.add_argument("--axe", type=Path, help="Local axe.min.js for automated accessibility checks")
    args = parser.parse_args()
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    fixture = LocalApp()
    fixture.setUp()
    if args.bundle or args.release_dir:
        target = args.release_dir.resolve() if args.release_dir else fixture.root / "frontend"
        if args.bundle:
            build(target)
        if not (target / "release.txt").is_file():
            raise RuntimeError("Expected a versioned frontend")
        fixture.app = create_app(dict(fixture.config, FRONTEND=target))
        fixture.agent = fixture.app.extensions["interviewer"]
    if args.ai:
        fixture.app.config["GEMINI_API_KEY"] = "mock"
        fixture.agent._call_llm = synthetic
    server = make_server("127.0.0.1", 0, fixture.app, threaded=True)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with sync_playwright() as playwright:
            chromium = args.browser in ("chrome", "msedge", "chromium")
            browser = (playwright.chromium.launch(channel=args.browser) if args.browser in ("chrome", "msedge")
                       else getattr(playwright, args.browser).launch())
            try:
                print(args.browser, browser.version, flush=True)
                exercise(browser, f"http://127.0.0.1:{server.server_port}", args.screenshots, chromium, args.axe, args.ai, args.camera)
            finally:
                browser.close()
        fixture.tearDown()
        print("Keyboard flow and layout checks passed.")
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
        fixture.doCleanups()


if __name__ == "__main__":
    main()
