import { action, element } from './ui.js';
import { api, startPage } from './api.js';

const { aiAvailable } = await startPage();
const el = id => document.getElementById(id);
const submit = el('submitBtn'), importer = el('importResume'), file = el('fileInput');
const error = el('uploadError'), message = el('importStatus'), consent = el('useAI');
const drop = el('dropArea');
let token, busy = false, epoch = 0;
let generating = false, localAvailable = false, offerLocal = false;
const initialHelp = 'Text-based PDF or DOCX · Up to 5 MB';
el('modeHint').textContent = aiAvailable ?
    'Gemini uses your profile to create questions after you consent.' :
    'Local practice uses matching Python, Java, SQL or data structure questions only.';
if (!aiAvailable) el('privacy').textContent =
    'Remove private details before uploading. The server extracts text and discards the file. Nothing goes to Gemini.';

function refresh() {
    submit.disabled = busy || !token || (aiAvailable && !consent.checked);
    importer.disabled = file.disabled = consent.disabled = busy;
    drop.setAttribute('aria-busy', String(busy && !generating));
    importer.setAttribute('aria-busy', String(busy && !generating));
    submit.setAttribute('aria-busy', String(generating));
    el('generation').hidden = !generating;
    el('localOption').hidden = !offerLocal || busy;
    el('localBtn').disabled = busy || !offerLocal;
    el('uploadPane').hidden = generating;
    const step = generating ? 3 : token ? 2 : 1;
    for (let i = 1; i <= 3; i++) {
        el('step' + i).setAttribute('aria-current', i === step ? 'step' : 'false');
        el('step' + i).classList.toggle('complete', i < step);
    }
}

function clear() {
    token = null;
    localAvailable = offerLocal = false;
    generating = false;
    drop.classList.toggle('ready', false);
    consent.checked = false;
    el('profile').hidden = el('aiChoice').hidden = el('uploaded').hidden = el('topicGroup').hidden = true;
    error.textContent = message.textContent = '';
    for (const section of ['topics', 'skills', 'languages', 'evidence']) el(section).replaceChildren();
    el('fileName').textContent = 'Drop your resume here';
    el('fileHelp').textContent = initialHelp;
    action(importer, 'Browse files', 'upload');
    action(submit, 'Build my interview', 'arrow', true);
    refresh();
}

function fail(text) {
    error.textContent = text;
    error.focus();
}

function showProfile({ topics, languages, projects, experience }) {
    const skills = topics.filter(label => !languages.includes(label) &&
        !(projects && label === 'Projects') && !(experience && label === 'Experience'));
    for (const [id, values] of Object.entries({ topics, skills, languages })) {
        el(id).replaceChildren(...values.map(label => element('span', label)));
    }
    el('topicGroup').hidden = !topics.length;
    el('languageGroup').hidden = !languages.length;
    el('skillGroup').hidden = !skills.length;
    el('excerpts').hidden = !projects && !experience;
    for (const [name, text] of [['Projects', projects], ['Experience', experience]]) {
        if (!text) continue;
        const details = element('details');
        details.open = text.length < 250;
        details.append(element('summary', name), element('p', text, 'content'));
        el('evidence').append(details);
    }
    el('profile').hidden = false;
    el('aiChoice').hidden = !aiAvailable;
}

async function upload(files) {
    if (busy || !files.length) return;
    clear();
    const resume = files[0];
    if (files.length !== 1) return fail('Choose one resume at a time.');
    if (!/\.(pdf|docx)$/i.test(resume.name)) return fail('Unsupported file. Choose a text-based PDF or DOCX.');
    if (!resume.size || resume.size > 5242880) return fail('Choose a nonempty file up to 5 MB.');
    const current = ++epoch;
    busy = true;
    refresh();
    el('fileName').textContent = resume.name;
    el('fileHelp').textContent = resume.name.split('.').pop().toUpperCase() + ' · ' +
        (resume.size >= 1048576 ? (resume.size / 1048576).toFixed(1) + ' MB' : Math.ceil(resume.size / 1024) + ' KB');
    importer.textContent = 'Uploading…';
    message.textContent = 'Uploading your resume…';
    const data = new FormData();
    data.append('resume', resume);
    try {
        const result = await api('parse-resume', data, 'POST', () => {
            if (current !== epoch) return;
            importer.textContent = 'Reading…';
            message.textContent = 'Reading your resume and extracting topics…';
        });
        if (current !== epoch) return;
        drop.classList.toggle('ready', true);
        el('uploaded').hidden = false;
        action(importer, 'Replace file', 'replace');
        showProfile(result.profile);
        token = result.resumeToken;
        localAvailable = Boolean(result.localPracticeAvailable);
        message.textContent = 'Resume ready. Check the extracted details before continuing.';
    } catch (err) {
        if (current !== epoch) return;
        clear();
        action(importer, 'Try another upload', 'upload');
        fail(err.message + (err.code === 'invalid_resume' ? ' Try a document with selectable text.' : ''));
    } finally {
        if (current === epoch) {
            busy = false;
            refresh();
            if (token) el('profile').focus();
        }
    }
}

importer.addEventListener('click', () => file.click());
file.addEventListener('change', () => {
    const files = Array.from(file.files);
    file.value = '';
    return upload(files);
});
drop.addEventListener('dragover', event => {
    event.preventDefault();
    if (!busy) drop.classList.toggle('dragging', true);
});
drop.addEventListener('dragleave', () => drop.classList.toggle('dragging', false));
drop.addEventListener('drop', event => {
    event.preventDefault();
    drop.classList.toggle('dragging', false);
    upload(event.dataTransfer.files);
});
window.addEventListener('pagehide', () => { epoch++; clear(); });
consent.addEventListener('change', refresh);
el('aiSetupForm').addEventListener('submit', event => {
    event.preventDefault();
    if (!submit.disabled) return build(Boolean(aiAvailable));
});
el('localBtn').addEventListener('click', () => {
    if (offerLocal) return build(false);
});

async function build(useAI) {
    if (busy || !token || (useAI && !consent.checked)) return;
    busy = generating = true;
    submit.textContent = 'Building interview…';
    refresh();
    error.textContent = '';
    el('building').textContent = useAI ? 'Creating your personalized interview…' : 'Preparing local practice…';
    el('generation').focus();
    const current = epoch;
    try {
        const setup = await api('attempts', { resumeToken: token, useAI });
        if (current === epoch) location.assign('/instruction.html?id=' + setup.id);
    } catch (err) {
        if (current !== epoch) return;
        if (err.code === 'resume_required' || err.status === 400) clear();
        else {
            if (useAI && localAvailable && err.code?.startsWith('generation_')) offerLocal = true;
            action(submit, aiAvailable ? 'Retry AI interview' : 'Retry interview setup', 'replace');
        }
        el('building').textContent = '';
        generating = false;
        message.textContent = '';
        busy = false;
        refresh();
        fail(err.message);
    }
}
clear();
