import { api, startPage } from './api.js';

const session = await startPage();
const byId = id => document.getElementById(id);
const skills = byId('skills');
const useAI = byId('useAI');
const submit = byId('submitBtn');
const file = byId('fileInput');
const error = byId('uploadError');
const importer = byId('importResume');
const message = byId('importStatus');
const formal = byId('formalCard'), friendly = byId('friendlyCard');
let persona = 'Formal', key = crypto.randomUUID(), busy = false;
byId('aiChoice').hidden = !session.aiAvailable;
if (!session.aiAvailable) byId('aiChoice').style.display = 'none';
useAI.checked = false;

function topics() {
    const values = new Map();
    for (const label of skills.value.split(',').map(s => s.trim()).filter(Boolean)) {
        values.set(label.toLowerCase(), label);
    }
    return [...values.values()];
}

function refresh() {
    const values = topics();
    submit.disabled = busy || !values.length || values.length > 10 || values.some(x => x.length > 80);
    submit.classList.toggle('ready', !submit.disabled);
    for (const control of [useAI, importer, skills]) control.disabled = busy;
    for (const card of [formal, friendly]) card.disabled = busy || !useAI.checked;
    byId('toneChoice').hidden = !useAI.checked;
    byId('modeHint').textContent = useAI.checked ?
        'AI practice uses a grading rubric. If generation fails, you’ll get a labeled local set.' :
        'Local practice uses short answers for Python, Java, SQL and data structures. Other topics use a general set. Nothing is sent to Gemini.';
}

function changed() {
    key = crypto.randomUUID();
    error.style.display = 'none';
    refresh();
    if (topics().length > 10 || topics().some(x => x.length > 80)) {
        showError('Choose up to ten topics, each at most 80 characters.');
    }
}

function showError(text) {
    error.textContent = text;
    error.style.display = 'block';
}

skills.addEventListener('input', changed);
useAI.addEventListener('change', changed);
for (const [card, tone] of [[formal, 'Formal'], [friendly, 'Friendly']]) {
    card.addEventListener('click', () => {
        persona = tone;
        for (const item of [formal, friendly]) {
            item.classList.toggle('selected', item === card);
            item.setAttribute('aria-pressed', String(item === card));
        }
        changed();
    });
}

importer.addEventListener('click', () => file.click());
file.addEventListener('change', async () => {
    const resume = file.files[0];
    file.value = '';
    if (!resume || busy) return;
    if (!/\.(pdf|docx)$/i.test(resume.name) || !resume.size || resume.size > 5 * 1024 * 1024) {
        return showError('Choose a nonempty PDF or DOCX file up to 5 MB.');
    }
    busy = true;
    changed();
    message.textContent = 'Finding technical skills…';
    const data = new FormData();
    data.append('resume', resume);
    data.append('useAI', String(useAI.checked));
    try {
        const result = await api('parse-resume', data);
        const existing = topics();
        const seen = new Set(existing.map(x => x.toLowerCase()));
        const extra = result.skills.filter(x => !seen.has(x.toLowerCase()));
        skills.value = [...existing, ...extra.slice(0, Math.max(0, 10 - existing.length))].join(', ');
        message.textContent = (result.source === 'fallback' ? 'Gemini unavailable. Local suggestions used. ' : '') +
            'Review the list and remove anything you don’t want to practice.';
    } catch (err) {
        message.textContent = '';
        showError(err.message + ' You can still enter skills manually.');
    } finally {
        busy = false;
        refresh();
        skills.focus();
    }
});

byId('aiSetupForm').addEventListener('submit', event => event.preventDefault());
submit.addEventListener('click', async () => {
    if (busy || submit.disabled) return;
    busy = true;
    refresh();
    try {
        const setup = await api('attempts', {
            skills: topics(), persona: useAI.checked ? persona : 'Formal', requestId: key, useAI: useAI.checked
        });
        location.assign('/instruction.html?id=' + setup.id);
    } catch (err) {
        showError(err.message);
        busy = false;
        refresh();
    }
});
refresh();

// --- Matrix Background Script ---
function initMatrix() {
    const c = document.getElementById('bgCanvas'), ctx = c.getContext('2d');
    c.width = window.innerWidth; c.height = window.innerHeight;
    const drops = Array(Math.floor(c.width/16)).fill(1);
    setInterval(() => {
        ctx.fillStyle = "rgba(2, 6, 23, 0.15)";
        ctx.fillRect(0,0,c.width,c.height);
        ctx.fillStyle = "#1e293b";
        ctx.font = "15px monospace";
        drops.forEach((y, i) => {
            ctx.fillText(Math.random() > 0.5 ? "0" : "1", i*16, y*16);
            if(y*16 > c.height && Math.random() > 0.98) drops[i] = 0;
            drops[i]++;
        });
    }, 40);
}
initMatrix();
