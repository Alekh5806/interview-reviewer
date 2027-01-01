import { api, attemptId, startPage } from './api.js';

await startPage();
const id = attemptId();
const container = document.getElementById('auditLog');
const status = document.getElementById('auditStatus');
const [restart, printButton] = document.querySelectorAll('.dock-btn');
printButton.disabled = true;
printButton.addEventListener('click', () => window.print());
restart.addEventListener('click', () => location.assign('/selection.html'));

function element(tag, className, text) {
    const node = document.createElement(tag);
    node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
}

function box(kind, label, text) {
    const node = element('div', 'box ' + kind);
    node.append(element('span', 'box-label', label), element('div', 'content', text));
    return node;
}

function renderAnswer(row, index) {
    const card = element('article', 'audit-card');
    const compare = element('div', 'compare-grid');
    compare.append(box('user', 'Your response', row.action === 'skip' ? 'Skipped' : row.user_answer),
        box('neural', 'Reference answer', row.expected_answer === '' ? '(empty string)' : row.expected_answer));
    const lines = [];
    if (row.action === 'skip') lines.push('Skipped. No points earned.');
    else if (row.grading === 'failed') lines.push('No grade available. Your answer is saved.');
    else if (row.grading === 'pending') lines.push('Awaiting evaluation.');
    else if (row.checks) {
        row.checks.forEach((check, i) => {
            lines.push((check.met ? 'Met · ' : 'Missing · ') + row.criteria[i]);
            if (check.met) lines.push('Evidence · “' + check.quote + '”');
        });
        lines.push('Next step · ' + row.nextStep);
        lines.push('Grader · ' + row.model + ' · ' + row.rubricVersion);
    }
    const points = row.maximum ? ' · ' + row.topic + ' · ' + (row.points ?? '—') + '/' + row.maximum + ' pts' : '';
    card.append(element('span', 'audit-id', 'Question ' + (index + 1) + points),
        element('div', 'question-text', row.question), compare,
        box('neural', 'Feedback', lines.join('\n')));
    container.append(card);
}

const path = 'attempts/' + id;
const retry = document.getElementById('retryGrades');
const grading = document.getElementById('gradingStatus');
let loading = false;

function showReport(report) {
    const submitted = new Date(report.submittedAt * 1000).toLocaleString();
    status.textContent = submitted + ' · ' + report.answered + ' answered · ' + report.skipped + ' skipped';
    document.getElementById('score').textContent = report.score == null ? '—' : report.score + '%';
    document.getElementById('points').textContent = report.maximum ?
        report.earned + ' of ' + report.maximum + ' points earned' + (report.score == null ? ' so far' : '') :
        'Earlier interview · no scoring rubric';
    document.getElementById('coverage').textContent = report.pending + ' pending · ' + report.failed +
        ' unavailable · Score = earned points ÷ possible points. Skips earn zero.';
    const origin = { gemini: 'AI feedback is for practice and may contain errors.',
        general: 'General set · short answers checked against accepted responses.',
        bank: 'Local set · short answers checked against accepted responses.',
        fallback_bank: 'AI unavailable. Local short-answer grading used.',
        fallback_general: 'AI unavailable. General short-answer grading used.',
        legacy: 'Previous interviews have no stored grading criteria.' };
    grading.textContent = (origin[report.questionSource] || '') +
        (report.score == null ? ' Final percentage withheld until all required grades are available.' : '');
    container.replaceChildren();
    report.answers.forEach(renderAnswer);
    printButton.disabled = report.pending > 0 || !report.answers.length;
    retry.hidden = !report.retryable;
    retry.textContent = 'Retry unavailable grades';
}

async function load(requeue = false) {
    if (loading) return;
    loading = true;
    retry.disabled = true;
    try {
        if (requeue) await api(path + '/retry-grading', {});
        let report = await api(path + '/report');
        showReport(report);
        // The CLI worker may be running concurrently. A lease prevents duplicate grading.
        for (let i = 0; report.pending && i < 10; i++) {
            const response = await api(path + '/grade', {});
            report = await api(path + '/report');
            showReport(report);
            if (!response.processed) break;
        }
        if (report.pending) {
            retry.hidden = false;
            retry.textContent = 'Refresh pending grades';
        }
    } catch (err) {
        grading.textContent = err.message + ' Reload to check your saved answers.';
        retry.hidden = false;
        retry.textContent = 'Refresh report';
    } finally {
        retry.disabled = loading = false;
    }
}

retry.addEventListener('click', () => load(retry.textContent === 'Retry unavailable grades'));
initMatrix();
await load();

function initMatrix() {
    const c = document.getElementById('matrixBg'), ctx = c.getContext('2d');
    c.width = window.innerWidth; c.height = window.innerHeight;
    const drops = Array(Math.floor(c.width / 18)).fill(1);
    setInterval(() => {
        ctx.fillStyle = "rgba(2, 6, 23, 0.15)"; ctx.fillRect(0, 0, c.width, c.height);
        ctx.fillStyle = "#1e293b"; ctx.font = "16px monospace";
        drops.forEach((y, i) => {
            ctx.fillText(Math.random() > 0.5 ? "0" : "1", i * 18, y * 16);
            if (y * 16 > c.height && Math.random() > 0.98) drops[i] = 0;
            drops[i]++;
        });
    }, 50);
}
