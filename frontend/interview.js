import { action as setAction, confirmAction, notify, questionTags, questionText } from './ui.js';
import { practiceTools } from './media.js';
import { api, attemptId, startPage } from './api.js';

await startPage();
const id = attemptId();
let source = "";
const base = 'attempts/' + id;
const submit = document.getElementById('submitBtn');
const skip = document.getElementById('skipBtn');
const pause = document.getElementById('pause');
const input = document.getElementById('ansInput');
const feedback = document.getElementById('saveState');
const retry = document.getElementById('retrySave');
let questions = [], curr = 0, busy = true, pending, debounce, saving = Promise.resolve();
const tools = practiceTools(input);
const title = document.getElementById('qDisplay');
const copy = document.getElementById('copy');
const coachToggle = document.getElementById('coachToggle');
const panel = document.getElementById('cameraPanel');
if (window.matchMedia?.('(max-width: 57rem)').matches) {
    coachToggle.setAttribute('aria-expanded', 'false');
    panel.hidden = true;
}
coachToggle.addEventListener('click', () => {
    panel.hidden = !panel.hidden;
    coachToggle.setAttribute('aria-expanded', String(!panel.hidden));
    if (panel.hidden) tools.closeCamera();
});
const updateLength = () => {
    document.getElementById('length').textContent = input.value.length + ' / 10,000';
};

function lock(value) {
    busy = input.readOnly = submit.disabled = skip.disabled = value;
    tools.lock(value);
    pause.disabled = value;
    retry.disabled = value;
}

function show(message, canRetry = false) {
    const validation = message.startsWith('Type an answer');
    const failed = !questions[curr] ? 'Unable to load' : pending ? 'Save unconfirmed' : 'Unable to save';
    feedback.textContent = canRetry ? failed : validation ? 'Answer required' : message;
    retry.hidden = !canRetry;
    document.getElementById('saveError').textContent = canRetry || validation ? message : '';
    feedback.className = canRetry || validation ? 'failed' : '';
}

function endpoint(item, operation) {
    return base + '/questions/' + item.id + '/' + operation;
}

async function loadQuestions() {
    lock(true);
    title.textContent = 'Loading your interview…';
    show('Fetching questions…');
    try {
        let attempt = await api(base);
        if (attempt.status === 'setup') attempt = await api(base + '/start', {});
        if (attempt.status === 'abandoned') return location.replace('/history.html');
        if (attempt.submittedAt) return finish();
        source = attempt.questionSource || 'legacy';
        questions = attempt.questions;
        curr = questions.findIndex(q => !q.action);
        if (curr < 0) return finish();
        render();
    } catch (error) {
        document.getElementById('qDisplay').textContent = 'Unable to load your interview.';
        show(error.message, true);
        retry.disabled = false;
        pause.disabled = false;
        retry.focus();
    }
}

function render() {
    const q = questions[curr];
    if (!q) return finish();
    pending = null;
    const samples = document.getElementById('codeSamples');
    const code = questionText(title, q.question, q.type, samples);
    document.getElementById('codePanel').hidden = !code;
    document.getElementById('codeLanguage').textContent = samples.children.length === 1
        ? samples.children[0].getAttribute('aria-label') : 'Code samples';
    copy.hidden = !code || !window.navigator?.clipboard?.writeText;
    copy.onclick = async () => {
        try {
            await window.navigator.clipboard.writeText(code);
            notify('Code copied');
        } catch {
            notify('Copy blocked. Select the code and copy it manually.');
        }
    };
    document.getElementById('qCount').textContent = 'Question ' + (curr + 1) + ' of ' + questions.length;
    const info = document.getElementById('questionInfo');
    const origin = { general: 'General practice', bank: 'Local practice', gemini: 'AI practice',
        fallback_general: 'AI unavailable · General practice', fallback_bank: 'AI unavailable · Local practice' };
    questionTags(info, q);
    document.getElementById('origin').textContent = origin[source] || 'Earlier interview';
    input.classList.toggle('mono', q.type === 'code');
    document.getElementById('answerHint').textContent = q.mode === 'exact' ?
        'Give only the requested term, formula or output.' : 'Explain your reasoning. Keep any code indentation.';
    const progress = document.getElementById('progress');
    progress.max = questions.length;
    progress.value = curr;
    setAction(submit, curr + 1 === questions.length ? 'Submit and finish' : 'Submit answer', 'arrow', true);
    input.value = q.draft;
    updateLength();
    show(q.draft ? 'Saved draft restored' : 'Drafts save automatically');
    lock(false);
    title.focus();
    tools.readQuestion(title.textContent);
}

// Serialize autosaves so a delayed response cannot overwrite a newer revision.
function flushDraft() {
    clearTimeout(debounce);
    const item = questions[curr];
    const text = input.value;
    saving = saving.catch(() => {}).then(async () => {
        if (item.draft !== text) {
            const data = await api(endpoint(item, 'draft'), { text, revision: item.revision }, 'PUT');
            item.revision = data.revision;
            item.draft = text;
        }
        if (!busy && input.value === text) show('Draft saved');
    });
    return saving;
}

input.addEventListener('input', () => {
    if (busy) return;
    pending = null;
    updateLength();
    show('Saving draft…');
    clearTimeout(debounce);
    debounce = setTimeout(() => flushDraft().catch(err => show('Draft not saved. ' + err.message, true)), 600);
});

async function sendAnswer(action) {
    if (busy || (action === 'answer' && submit.disabled)) return;
    if (action === 'answer' && !input.value.trim()) {
        input.focus();
        return show('Type an answer or select Skip question.');
    }
    if (action === 'skip' && pending?.action !== 'skip') {
        tools.lock(true);
        const confirmed = await confirmAction(skip, 'Skip this question?',
            'This earns zero points and you can’t return to this question.' +
            (input.value.trim() ? ' Your draft will be discarded.' : ''), 'Skip question');
        if (!confirmed) {
            tools.lock(false);
            return;
        }
    }
    const item = questions[curr];
    lock(true);
    const target = action === 'skip' ? skip : submit;
    target.setAttribute('aria-busy', 'true');
    show('Saving response…');
    try {
        // Keep the exact payload and request ID until the server acknowledges it.
        if (!pending || pending.action !== action) {
            await flushDraft();
            pending = { requestId: crypto.randomUUID(), action, revision: item.revision };
            if (action === 'answer') pending.answer = input.value;
        }
        await api(endpoint(item, 'submission'), pending, 'PUT');
    } catch (err) {
        lock(false);
        show('Save not confirmed. ' + err.message, true);
        retry.focus();
        return;
    } finally {
        target.setAttribute('aria-busy', 'false');
    }
    pending = null;
    curr++;
    render();
}

submit.addEventListener('click', () => sendAnswer('answer'));
skip.addEventListener('click', () => sendAnswer('skip'));
retry.addEventListener('click', () => {
    if (!questions[curr]) return loadQuestions();
    if (pending) return sendAnswer(pending.action);
    return flushDraft().catch(err => show('Draft not saved. ' + err.message, true));
});
pause.addEventListener('click', async event => {
    event.preventDefault();
    if (!questions[curr]) return location.assign('/history.html');
    if (busy) return;
    lock(true);
    show('Saving draft…');
    try {
        await flushDraft();
        tools.stop();
        location.assign('/history.html');
    } catch (err) {
        lock(false);
        show('Draft not saved. ' + err.message, true);
    }
});
window.addEventListener('beforeunload', event => {
    const q = questions[curr];
    if (q && input.value !== q.draft) {
        event.preventDefault();
        event.returnValue = true;
    }
});

window.addEventListener('pagehide', () => clearTimeout(debounce));

function finish() {
    tools.stop();
    location.replace('/result.html?id=' + id);
}


await loadQuestions();
