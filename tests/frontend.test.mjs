import assert from 'node:assert/strict';
import test from 'node:test';
import { coach } from '../frontend/presence.js';
import { practiceTools } from '../frontend/media.js';
import { questionText } from '../frontend/ui.js';

const id = 'a'.repeat(32);
const path = '/api/attempts/' + id;

class Element {
    constructor(text = '') { this.textContent = text; }
    children = [];
    handlers = {};
    style = {};
    classList = { toggle() {} };
    value = '';
    getAttribute(key) { return this[key]; }
    setAttribute(key, value) { this[key] = value; }
    append(...elements) { this.children.push(...elements); }
    replaceChildren(...elements) { this.children = elements; }
    addEventListener(event, fn) { this.handlers[event] = fn; }
    dispatchEvent(event) { this.handlers[event.type]?.(event); }
    focus() { this.focused = true; }
    showModal() { this.children[2].children[document.confirmDialog ? 1 : 0].onclick(); }
    close(value) { this.returnValue = value; this.handlers.close(); }
    remove() { this.removed = true; }
    set innerHTML(_) { throw new Error('Unexpected HTML interpretation'); }
}

function page(t, respond, aiAvailable = false) {
    const restart = new Element();
    const nodes = {};
    const navigation = [];
    const print = new Element();
    const events = {};
    const doubles = {
        document: {
            getElementById: key => nodes[key] ??= new Element(), body: new Element(),
            querySelectorAll: selector => selector === '.dock-btn' ? [restart, print] : [], addEventListener(name, fn) { events[name] = fn; }, createElement: () => new Element(),
            createElementNS: () => new Element()
        },
        sessionStorage: { getItem: () => 'before' },
        window: { addEventListener(name, fn) { events[name] = fn; }, innerWidth: 320 },
        location: { search: '?id=' + id, assign: url => navigation.push(url), replace: url => navigation.push(url) },
        setInterval: () => 0,
        fetch: async (url, options) => {
            assert.equal(options.credentials, 'same-origin');
            if (options.method) assert.equal(options.headers['X-CSRF-Token'], 'synthetic');
            const data = url === '/api/session' ?
                { aiAvailable, csrfToken: 'synthetic', authenticated: true, candidateId: 'before' } : await respond(url, options);
            return data instanceof Response ? data : Response.json({ success: true, data });
        }
    };
    for (const [name, value] of Object.entries(doubles)) {
        const old = globalThis[name];
        globalThis[name] = value;
        t.after(() => { globalThis[name] = old; });
    }
    return { nodes, restart, navigation, events, print };
}

test('report renders code literally and starting again preserves the interview', async t => {
    const code = 'if (a < b) return "<strong>yes</strong>";';
    const calls = [];
    const ui = page(t, url => {
        calls.push(url);
        return { answers: [{ question: 'Example', expected_answer: code, user_answer: code }] };
    });
    await import('../frontend/result.js');
    const compare = ui.nodes.auditLog.children[0].children[1].children[2];
    assert.equal(compare.children[0].children[1].textContent, code);
    assert.equal(compare.children[1].children[1].textContent, code);
    await ui.restart.handlers.click();
    assert.deepEqual(calls, [path + '/report']);
    assert.deepEqual(ui.navigation, ['/selection.html']);
});

test('lost confirmation keeps the draft and resends the original request once', async t => {
    const writes = [];
    const ui = page(t, (url, options) => {
        if (url === path) {
            return { status: 'active', skills: ['SQL'], questions: [
                { id: 'one', question: 'First', draft: 'draft', revision: 1 },
                { id: 'two', question: 'Second', draft: '', revision: 0 }
            ] };
        }
        assert.equal(options.method, 'PUT');
        assert.equal(ui.nodes.skipBtn.disabled, true);
        assert.equal(ui.nodes.submitBtn.disabled, true);
        if (url.endsWith('/draft')) {
            assert.deepEqual(JSON.parse(options.body), { text: 'updated', revision: 1 });
            return { revision: 2 };
        }
        assert.equal(url, path + '/questions/one/submission');
        writes.push(JSON.parse(options.body));
        if (writes.length === 1) throw new Error('Dropped connection');
        return { receivedAt: 123 };
    });
    const spoken = [];
    window.SpeechSynthesisUtterance = class { constructor(text) { this.text = text; } };
    window.speechSynthesis = { speak(item) { spoken.push(item.text); item.onend(); }, cancel() {} };
    await import('../frontend/interview.js');
    const { ansInput, qDisplay, submitBtn, retrySave } = ui.nodes;
    assert.equal(ansInput.value, 'draft');
    ansInput.value = 'updated';
    ansInput.handlers.input();
    await submitBtn.handlers.click();
    assert.equal(qDisplay.textContent, 'First');
    assert.equal(ansInput.value, 'updated');
    assert.equal(retrySave.hidden, false);
    await retrySave.handlers.click();
    assert.equal(writes.length, 2);
    assert.equal(writes[0].revision, 2);
    assert.deepEqual(writes[0], writes[1]);
    assert.equal(qDisplay.textContent, 'Second');
    assert.deepEqual(spoken, ['First', 'Second']);
});


test('history resumes the chosen attempt and requires confirmation before deleting just that row', async t => {
    const items = [{ id, skills: ['SQL'], persona: 'Formal', status: 'active', createdAt: 10, expiresAt: 100 }];
    let deletes = 0;
    const ui = page(t, (url, options) => {
        if (url === '/api/attempts?page=1') return { items, hasMore: false };
        assert.equal(url, path);
        if (!options.method) return { questions: [{ action: 'answer' }, { action: null }] };
        assert.equal(options.method, 'DELETE');
        assert.equal(options.headers['X-CSRF-Token'], 'synthetic');
        assert.deepEqual(JSON.parse(options.body), { confirm: id });
        deletes++;
        items.pop();
        return null;
    });
    document.confirmDialog = false;
    await import('../frontend/history.js');
    const list = ui.nodes.list;
    const [resume, end, remove] = list.children[0].children[1].children;
    assert.equal(resume.href, '/interview.html?id=' + id);
    assert.equal(end.textContent, 'End early');
    await remove.handlers.click();
    assert.equal(deletes, 0);
    assert.equal(remove.focused, true);
    document.confirmDialog = true;
    await remove.handlers.click();
    assert.equal(deletes, 1);
    assert.equal(list.children.length, 0);
});

const uploaded = { profile: { topics: ['SQL'], projects: 'Built Atlas', languages: ['SQL'] },
    resumeToken: 'signed-upload' };

test('setup requires an upload and consent before AI generation', async t => {
    const calls = [];
    const ui = page(t, (url, options) => {
        if (url === '/api/parse-resume') return uploaded;
        calls.push([url, JSON.parse(options.body)]);
        return { id };
    }, true);
    await import('../frontend/selection.js');
    const { useAI, fileInput, submitBtn, aiSetupForm } = ui.nodes;
    assert.equal(useAI.checked, false);
    assert.equal(submitBtn.disabled, true);
    fileInput.files = [new File(['sample'], 'sample.docx')];
    await fileInput.handlers.change();
    assert.equal(submitBtn.disabled, true);
    useAI.checked = true;
    useAI.handlers.change();
    assert.equal(submitBtn.disabled, false);
    await aiSetupForm.handlers.submit({ preventDefault() {} });
    assert.deepEqual(calls, [['/api/attempts', { resumeToken: 'signed-upload', useAI: true }]]);
    assert.deepEqual(ui.navigation, ['/instruction.html?id=' + id]);
});

test('failed grades withhold the percentage and retry shows quoted feedback as text', async t => {
    let state = 'failed';
    const calls = [];
    const ui = page(t, url => {
        calls.push(url);
        if (url === path + '/retry-grading') {
            state = 'pending';
            return { queued: 1 };
        }
        if (url === path + '/grade') {
            assert.equal(ui.nodes.score.textContent, '—');
            assert.match(ui.nodes.coverage.textContent, /1 pending/);
            state = 'complete';
            return { processed: true };
        }
        assert.equal(url, path + '/report');
        const done = state === 'complete';
        return {
            submittedAt: 123, answered: 1, skipped: 0, pending: Number(state === 'pending'),
            failed: Number(state === 'failed'), retryable: state === 'failed', questionSource: 'gemini',
            score: done ? 50 : null, earned: done ? 5 : 0, maximum: 10,
            answers: [{ question: 'Example', grading: state, topic: 'Java', maximum: 10,
                error: state === 'failed' ? 'daily_limit' : null,
                user_answer: '<T>', expected_answer: 'Type parameter', points: done ? 5 : null,
                criteria: ['Syntax', 'Purpose'], model: 'test', rubricVersion: 'practice-v1',
                checks: [{ met: true, quote: '<T>' }, { met: false, quote: '' }], nextStep: 'Explain T.' }]
        };
    });
    await import('../frontend/result.js?grading');
    const { retryGrades, score, points, auditLog } = ui.nodes;
    assert.equal(score.textContent, '—');
    assert.match(ui.nodes.gradingStatus.textContent, /midnight UTC/);
    assert.equal(retryGrades.hidden, false);
    assert.equal(ui.print.disabled, true);
    await retryGrades.handlers.click();
    assert.equal(retryGrades.hidden, true);
    assert.doesNotMatch(ui.nodes.gradingStatus.textContent, /midnight UTC/);
    assert.equal(score.textContent, '50%');
    assert.equal(ui.print.disabled, false);
    assert.equal(ui.nodes.skillScores.children[0].children[2].textContent, '5 / 10 pts');
    window.print = () => { throw new Error('Blocked'); };
    ui.print.handlers.click();
    assert.match(ui.nodes.printStatus.textContent, /print dialog/);
    assert.equal(ui.print.disabled, false);
    assert.match(points.textContent, /5 of 10 points/);
    const feedback = auditLog.children[0].children[1].children[3].children[1].textContent;
    assert.match(feedback, /Evidence .*<T>/);
    assert.match(feedback, /Missing .*Purpose/);
    assert.match(feedback, /Explain T/);
    assert.deepEqual(calls, ['/report', '/retry-grading', '/report', '/grade', '/report'].map(x => path + x));
});


test('camera permission is separate, late grants close and exiting releases the stream', async t => {
    const { nodes, events } = page(t);
    let request, resolve;
    let stops = 0;
    const stream = { getTracks: () => [{ addEventListener() {}, stop() { stops++; } }] };
    window.navigator = { mediaDevices: {
        getUserMedia(options) {
            request = options;
            return new Promise(done => { resolve = done; });
        }
    } };
    const tools = practiceTools(new Element());
    tools.lock(false);
    assert.equal(request, undefined);
    assert.equal(nodes.micBtn.disabled, true);
    const pending = nodes.camera.handlers.click();
    assert.deepEqual(request, { video: true, audio: false });
    await nodes.camera.handlers.click();
    resolve(stream);
    await pending;
    assert.equal(stops, 1);
    assert.equal(nodes.videoFeed.hidden, true);
    nodes.videoFeed.play = async () => {};
    const again = nodes.camera.handlers.click();
    resolve(stream);
    await again;
    assert.equal(nodes.videoFeed.hidden, false);
    events.pagehide();
    assert.equal(nodes.videoFeed.srcObject, null);
    assert.equal(stops, 2);
    window.navigator.mediaDevices.getUserMedia = async () => { throw new DOMException('', 'NotAllowedError'); };
    await nodes.camera.handlers.click();
    assert.match(nodes.cameraStatus.textContent, /denied/);
});

test('only active final speech reaches the editor and permission errors leave typing available', t => {
    const { nodes, events } = page(t);
    let recognition;
    let writes = 0;
    window.SpeechRecognition = class {
        start() { recognition = this; this.onstart(); }
        abort() { this.aborted = true; }
    };
    const input = new Element();
    input.handlers.input = () => writes++;
    const tools = practiceTools(input);
    tools.lock(false);
    assert.equal(recognition, undefined);
    nodes.micBtn.handlers.click();
    const first = recognition;
    const phrase = { resultIndex: 0, results: [{ isFinal: true, 0: { transcript: 'hello' } }] };
    first.onresult(phrase);
    assert.equal(input.value, 'hello');
    tools.lock(true);
    tools.lock(false);
    assert.equal(first.aborted, true);
    nodes.micBtn.handlers.click();
    first.onresult(phrase);
    assert.equal(writes, 1);
    recognition.onerror({ error: 'no-speech' });
    assert.match(nodes.micStatus.textContent, /No speech/);
    nodes.micBtn.handlers.click();
    recognition.onerror({ error: 'not-allowed' });
    assert.match(nodes.micStatus.textContent, /denied/);
    nodes.micBtn.handlers.click();
    events.pagehide();
    assert.equal(recognition.aborted, true);
});

test('read-aloud starts on request and can pause, resume and stop', t => {
    const { nodes } = page(t);
    const calls = [];
    window.SpeechSynthesisUtterance = class { constructor(text) { this.text = text; } };
    window.speechSynthesis = {
        speak(item) { calls.push(item.text); }, pause() { calls.push('pause'); },
        resume() { calls.push('resume'); }, cancel() { calls.push('cancel'); }
    };
    const tools = practiceTools(new Element());
    tools.lock(false);
    document.getElementById('qDisplay').textContent = 'Question';
    assert.deepEqual(calls, []);
    for (let i = 0; i < 3; i++) nodes.read.handlers.click();
    tools.lock(true);
    assert.deepEqual(calls, ['Question', 'pause', 'resume', 'cancel']);
});

test('auto-read follows the question, respects opt-out and yields to dictation', t => {
    const { nodes, events } = page(t);
    const spoken = [];
    let cancels = 0;
    const preferences = new Map();
    sessionStorage.getItem = key => preferences.get(key);
    sessionStorage.setItem = (key, value) => preferences.set(key, value);
    window.SpeechSynthesisUtterance = class { constructor(text) { this.text = text; } };
    window.speechSynthesis = {
        speak(item) { spoken.push(item); item.onstart(); },
        cancel() { cancels++; }
    };
    window.SpeechRecognition = class { start() { this.onstart(); } abort() {} };
    const tools = practiceTools(new Element());
    tools.lock(false);
    assert.ok(nodes.autoRead.checked);
    tools.readQuestion('First?');
    tools.readQuestion('Second?');
    spoken[0].onend();
    assert.equal(cancels, 1);
    nodes.micBtn.handlers.click();
    assert.equal(cancels, 2);
    nodes.micBtn.handlers.click();
    nodes.autoRead.checked = false;
    nodes.autoRead.handlers.change();
    assert.equal(preferences.get('reviewer_auto_read'), 'off');
    tools.readQuestion('Third?');
    assert.deepEqual(spoken.map(item => item.text), ['First?', 'Second?']);
    nodes.autoRead.checked = true;
    nodes.autoRead.handlers.change();
    assert.equal(spoken[2].text, 'Third?');
    spoken[2].onerror({ error: 'not-allowed' });
    assert.match(nodes.readStatus.textContent, /Read aloud/);
    assert.equal(nodes.micBtn.disabled, false);
    document.hidden = true;
    tools.readQuestion('Fourth?');
    assert.equal(spoken.length, 3);
    document.hidden = false;
    events.visibilitychange();
    events.visibilitychange();
    assert.equal(spoken.length, 4);
    assert.equal(spoken[3].text, 'Fourth?');
    events.pagehide();
    assert.equal(cancels, 4);
});

test('invalid replacement clears stale status and protected edits survive a late import', async t => {
    let resolve, requests = 0;
    const { nodes, events } = page(t, () => {
        requests++;
        return new Promise(done => { resolve = done; });
    });
    await import('../frontend/selection.js?file');
    const change = name => {
        nodes.fileInput.files = [new File(['sample'], name)];
        return nodes.fileInput.handlers.change();
    };
    const first = change('resume.pdf');
    assert.equal(nodes.importResume.disabled, true);
    await change('other.docx');
    assert.equal(requests, 1);
    resolve(uploaded);
    await first;
    assert.equal(nodes.topics.children[0].textContent, 'SQL');
    await change('wrong.txt');
    assert.equal(nodes.importStatus.textContent, '');
    assert.match(nodes.uploadError.textContent, /PDF/);
    const last = change('updated.docx');
    events.pagehide();
    resolve(uploaded);
    await last;
    assert.equal(nodes.submitBtn.disabled, true);
    assert.equal(nodes.topics.children.length, 0);
});

test('empty and unavailable reports have distinct states and cannot be exported', async t => {
    const ui = page(t, () => { throw new Error('lost'); });
    await import('../frontend/result.js?unavailable');
    assert.equal(ui.nodes.reportState.textContent, 'Report unavailable');
    assert.equal(ui.print.disabled, true);
    const empty = page(t, () => ({ answers: [], pending: 0 }));
    await import('../frontend/result.js?empty');
    assert.equal(empty.nodes.reportState.textContent, 'No answers in this report');
    assert.equal(empty.print.disabled, true);
});


test('camera cues distinguish framing, multiple faces, blinks and sustained closure', () => {
    const guide = coach();
    const open = { count: 1, x: .5, y: .5, height: .42, tilt: 0, blink: .05 };
    assert.equal(guide.observe({ count: 0 }, 1).face, 'No face detected');
    assert.equal(guide.observe({ count: 2 }, 2).face, 'Multiple faces');
    assert.equal(guide.observe(open, 3).framing, 'Centered');
    assert.equal(guide.observe({ ...open, x: .9 }, 4).framing, 'Move to center');
    assert.equal(guide.observe({ ...open, height: .15 }, 5).framing, 'Move closer');
    const closed = { ...open, blink: .8 };
    assert.equal(guide.observe(closed, 20).eyes, 'Blink');
    guide.observe(closed, 1020);
    assert.match(guide.observe(closed, 2100).eyes, /Closed/);
    assert.equal(guide.observe(open, 2200).eyes, 'Open');
    assert.equal(guide.observe(closed, 5000).eyes, 'Blink');
});

test('movement check needs a continuous face, correct tilt, return, close and reopen', () => {
    const guide = coach();
    let now = 0;
    const sample = { count: 1, x: .5, y: .5, height: .45, tilt: 0, blink: 0 };
    function frames(overrides) {
        let result;
        for (let i = 0; i < 3; i++) result = guide.observe({ ...sample, ...overrides }, now += 130);
        return result;
    }
    guide.challenge(1, now);
    assert.match(frames({}).prompt, /left/);
    assert.match(frames({ tilt: -.32 }).prompt, /left/);
    assert.equal(frames({ count: 2 }).active, false);
    guide.challenge(-1, now);
    assert.match(frames({}).prompt, /right/);
    assert.match(frames({ tilt: -.35 }).prompt, /Return/);
    assert.match(frames({}).prompt, /Close/);
    assert.match(frames({ blink: .8 }).prompt, /Open/);
    assert.match(frames({}).prompt, /Movement detected/);
});

test('expired resume clears extracted details and requires a fresh opt-in', async t => {
    const { nodes } = page(t, url => url === '/api/parse-resume' ? uploaded :
        Response.json({ success: false, code: 'resume_required', message: 'Upload again.' }, { status: 400 }), true);
    await import('../frontend/selection.js?expired');
    nodes.fileInput.files = [new File(['sample'], 'resume.docx')];
    await nodes.fileInput.handlers.change();
    nodes.useAI.checked = true;
    nodes.useAI.handlers.change();
    await nodes.aiSetupForm.handlers.submit({ preventDefault() {} });
    assert.equal(nodes.useAI.checked, false);
    assert.equal(nodes.submitBtn.disabled, true);
    assert.equal(nodes.profile.hidden, true);
    assert.equal(nodes.topics.children.length, 0);
    assert.equal(nodes.step1['aria-current'], 'step');
    assert.match(nodes.uploadError.textContent, /Upload again/);
});

test('missing grades stay unscored and incomplete interviews link back to the right session', async t => {
    const legacy = page(t, () => ({ questionSource: 'legacy', score: null, maximum: 0,
        answers: [{ question: 'Old question', grading: 'failed', maximum: null, points: null }] }));
    await import('../frontend/result.js?legacy');
    assert.equal(legacy.nodes.reportState.textContent, 'Earlier interview');
    assert.equal(legacy.nodes.score.textContent, '—');
    assert.equal(legacy.nodes.arc.style.visibility, 'hidden');
    assert.equal(legacy.nodes.analysis.hidden, true);
    assert.equal(legacy.print.disabled, true);
    const partial = page(t, () => Response.json({ success: false, message: 'Finish first.' }, { status: 409 }));
    await import('../frontend/result.js?partial');
    assert.equal(partial.nodes.reportState.textContent, 'Interview incomplete');
    assert.equal(partial.nodes.resume.href, '/interview.html?id=' + id);
    assert.equal(partial.nodes.resume.hidden, false);
    assert.equal(partial.nodes.summary.hidden, true);
    assert.equal(partial.print.disabled, true);
});

test('formatting preserves code indentation, operators and HTML-like text verbatim', t => {
    page(t);
    const code = 'if (a < b) {\n    return "<img src=x onerror=alert(1)>";\n}';
    const heading = new Element(), samples = new Element();
    assert.equal(questionText(heading, 'Explain:\n```js\n' + code + '\n```', 'code', samples), code);
    assert.equal(heading.textContent, 'Explain:');
    const read = part => typeof part === 'string' ? part : part.textContent + part.children.map(read).join('');
    assert.equal(read(samples), code);
    assert.equal(samples.children[0].getAttribute('aria-label'), 'JavaScript');
    assert.equal(samples.children[0].tabIndex, 0);
    assert.equal(questionText(heading, 'What does `len(set(values))` return?', 'code', samples), 'len(set(values))');
    assert.equal(heading.textContent, 'What does the code below return?');
    assert.equal(questionText(heading, 'Predict output: print(x)', 'code', samples), 'print(x)');
    assert.equal(questionText(heading, 'Explain indexes.', 'theory', samples), '');
    assert.equal(samples.children.length, 0);
});

test('history pagination requests the next server page and does not grade sessions', async t => {
    const calls = [];
    const { nodes } = page(t, (url, options) => {
        calls.push(url);
        assert.equal(options.method, undefined);
        const second = url.endsWith('=2');
        return { items: [{ id, skills: [second ? 'Java' : 'SQL'], status: 'setup', createdAt: 10, expiresAt: 100 }],
            hasMore: !second };
    });
    await import('../frontend/history.js?pages');
    assert.equal(nodes.previous.disabled, true);
    assert.equal(nodes.next.disabled, false);
    await nodes.next.handlers.click();
    assert.equal(nodes.page.textContent, 'Page 2');
    assert.equal(nodes.previous.disabled, false);
    assert.equal(nodes.next.disabled, true);
    await nodes.previous.handlers.click();
    assert.deepEqual(calls, ['/api/attempts?page=1', '/api/attempts?page=2', '/api/attempts?page=1']);
});

test('AI quota error retains the upload and local practice requires an explicit click', async t => {
    const calls = [];
    const { nodes, navigation } = page(t, (url, options) => {
        if (url === '/api/parse-resume') return { ...uploaded, localPracticeAvailable: true };
        const data = JSON.parse(options.body);
        calls.push(data);
        if (data.useAI) return Response.json({ success: false, code: 'generation_quota',
            message: 'Gemini reached a quota limit.' }, { status: 503 });
        return { id };
    }, true);
    await import('../frontend/selection.js?quota');
    nodes.fileInput.files = [new File(['sample'], 'resume.pdf')];
    await nodes.fileInput.handlers.change();
    assert.equal(nodes.localOption.hidden, true);
    nodes.useAI.checked = true;
    nodes.useAI.handlers.change();
    await nodes.aiSetupForm.handlers.submit({ preventDefault() {} });
    assert.match(nodes.uploadError.textContent, /quota/);
    assert.equal(nodes.localOption.hidden, false);
    assert.equal(nodes.profile.hidden, false);
    assert.equal(calls.length, 1);
    await nodes.localBtn.handlers.click();
    assert.deepEqual(calls[1], { resumeToken: 'signed-upload', useAI: false });
    assert.deepEqual(navigation, ['/instruction.html?id=' + id]);
});
