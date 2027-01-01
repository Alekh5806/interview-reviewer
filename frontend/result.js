import { api, startPage } from './api.js';

await startPage();
const container = document.getElementById('auditLog');
const status = document.getElementById('auditStatus');
const [restart, printButton] = document.querySelectorAll('.dock-btn');
printButton.disabled = true;
printButton.addEventListener('click', () => window.print());
restart.addEventListener('click', async () => {
    if (!confirm('Start again and clear all of your saved answers?')) return;
    restart.disabled = true;
    try {
        await api('clear-session', {});
        sessionStorage.removeItem('active_questions');
        sessionStorage.removeItem('active_index');
        location.assign('/selection.html');
    } catch (err) {
        status.textContent = err.message;
        restart.disabled = false;
    }
});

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
    compare.append(box('user', 'Your response', row.user_answer),
        box('neural', 'Reference answer', row.expected_answer || 'No reference provided.'));
    card.append(element('span', 'audit-id', 'Question ' + (index + 1)),
        element('div', 'question-text', row.question), compare,
        box('neural', 'Analysis', row.evaluation));
    container.append(card);
}

initMatrix();
try {
    const rows = await api('history');
    status.textContent = rows.length ? 'Saved responses: ' + rows.length : 'No saved responses.';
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
