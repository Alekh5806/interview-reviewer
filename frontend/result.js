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
    card.append(element('span', 'audit-id', 'Question ' + (index + 1)),
        element('div', 'question-text', row.question), compare,
        box('neural', 'Analysis', row.action === 'skip' ? 'Skipped' :
            row.evaluation || (row.grading === 'failed' ? 'Grading unavailable.' : 'Awaiting evaluation.')));
    container.append(card);
}

initMatrix();
try {
    const report = await api('attempts/' + id + '/report');
    const rows = report.answers;
    const submitted = new Date(report.submittedAt * 1000).toLocaleString();
    const skipped = rows.filter(row => row.action === 'skip').length;
    status.textContent = submitted + ' · ' + (rows.length - skipped) + ' answered · ' + skipped + ' skipped';
    rows.forEach(renderAnswer);
    printButton.disabled = !rows.length;
} catch (err) {
    status.textContent = err.message;
}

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
