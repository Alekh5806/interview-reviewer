import { api, attemptId, startPage } from './api.js';
import { action, dateLabel, element, icon, questionTags, questionText } from './ui.js';

await startPage();
const id = attemptId();
const byId = id => document.getElementById(id);
const container = byId('auditLog');
const status = byId('auditStatus');
const [restart, printButton] = document.querySelectorAll('.dock-btn');
printButton.disabled = true;
restart.addEventListener('click', () => location.assign('/selection.html'));

const path = 'attempts/' + id;
const retry = byId('retryGrades');
const grading = byId('gradingStatus');
const state = byId('reportState');
const summary = byId('summary');
const resume = byId('resume');
const printStatus = byId('printStatus');
let loading = false, requeue = false, metadata, latest;

printButton.addEventListener('click', () => {
    if (loading || printButton.disabled) return;
    printStatus.textContent = '';
    printButton.disabled = true;
    try {
        window.print();
    } catch {
        printStatus.textContent = 'Could not open the print dialog. Try your browser’s Print command.';
    } finally {
        printButton.disabled = false;
        printButton.focus();
    }
});

function box(kind, label, text) {
    const node = element('div', '', 'box ' + kind);
    node.append(element('h4', label), element('div', text, 'content'));
    return node;
}

function feedbackFor(row) {
    if (row.action === 'skip') return 'Skipped. No points earned.';
    if (row.grading === 'failed') return 'No grade available. Your answer is saved.';
    if (row.grading === 'pending') return 'Awaiting evaluation.';
    const lines = [];
    row.checks?.forEach((check, i) => {
        lines.push((check.met ? 'Met · ' : 'Missing · ') + row.criteria[i]);
        if (check.met && check.quote) lines.push('Evidence · “' + check.quote + '”');
    });
    if (row.nextStep) lines.push('Next step · ' + row.nextStep);
    if (row.model) lines.push('Grader · ' + [row.model, row.rubricVersion].filter(Boolean).join(' · '));
    return lines.join('\n');
}

// Preserve the open sections and keyboard focus while grades arrive.
const reviews = [];
function setExpanded(entry, open) {
    entry.open = open;
    entry.toggle.setAttribute('aria-expanded', String(open));
    entry.card.classList.toggle('expanded', open);
}

function updateExpandButton() {
    const all = reviews.every(entry => entry.open);
    action(byId('expand'), all ? 'Collapse all' : 'Expand all', all ? 'up' : 'down', true);
}

byId('expand').addEventListener('click', () => {
    const open = !reviews.every(entry => entry.open);
    reviews.forEach(entry => setExpanded(entry, open));
    updateExpandButton();
});

function createReview(row, index) {
    const card = element('article', '', 'audit-card');
    const heading = element('h3');
    const toggle = element('button', '', 'toggle');
    const body = element('div', '', 'review-body');
    body.id = 'answer-' + index;
    toggle.setAttribute('aria-controls', body.id);
    const label = element('span', 'Question ' + (index + 1), 'eyebrow');
    const title = row.question.split('```')[0].trim().replaceAll('`', '');
    const preview = element('span', title || 'Code sample', 'preview-text');
    const earned = element('span', '', 'mono');
    toggle.append(label, preview, earned, icon('down'));
    heading.append(toggle);
    const tags = element('div', '', 'tags');
    const prompt = element('div', '', 'question-text');
    const compare = element('div', '', 'compare-grid');
    compare.append(box('user', 'Your response', row.action === 'skip' ? 'Skipped' : row.user_answer));
    if (row.expected_answer != null) {
        compare.append(box('reference', 'Reference answer', row.expected_answer === '' ? '(empty string)' : row.expected_answer));
    }
    const feedback = box('evaluation', 'Feedback', '');
    body.append(tags, prompt, compare, feedback);
    card.append(heading, body);
    const entry = { card, toggle, earned, feedback, tags, prompt, compare };
    setExpanded(entry, false);
    toggle.addEventListener('click', () => {
        setExpanded(entry, !entry.open);
        updateExpandButton();
    });
    container.append(card);
    return entry;
}

function renderAnswer(row, index) {
    const entry = reviews[index] ??= createReview(row, index);
    if (!entry.formatted || entry.type !== row.type) {
        questionText(entry.prompt, row.question, row.type);
        entry.compare.classList.toggle('technical', row.type === 'code');
        questionTags(entry.tags, row);
        entry.type = row.type;
        entry.formatted = true;
    }
    const points = row.maximum && row.points != null ? row.points + '/' + row.maximum + ' pts' : '';
    entry.earned.textContent = row.action === 'skip' ? 'Skipped' + (points ? ' · ' + points : '') :
        points || (row.grading === 'pending' ? 'Pending' : 'Unscored');
    const feedback = feedbackFor(row);
    entry.feedback.hidden = !feedback;
    entry.feedback.children[1].textContent = feedback;
}

const breakdowns = [
    ['byTopic', 'bySkills', 'skillScores', row => row.topic],
    ['byType', 'byFormats', 'formatScores', row => ({ theory: 'Theory', code: 'Code reasoning' })[row.type]],
    ['byDifficulty', 'byLevels', 'levelScores', row => ({ easy: 'Easy', medium: 'Medium', hard: 'Hard' })[row.difficulty]]
];
let selected = 'byTopic';
function selectBreakdown(key) {
    selected = key;
    for (const [button, group] of breakdowns) {
        byId(button).setAttribute('aria-pressed', String(button === key));
        byId(group).classList.toggle('current', button === key);
    }
}
for (const [button] of breakdowns) {
    byId(button).addEventListener('click', () => selectBreakdown(button));
}

function plot(rows, list, category) {
    const groups = new Map();
    for (const row of rows) {
        const label = category(row);
        if (!row.maximum || !label) continue;
        const group = groups.get(label) || { total: 0, cents: 0, waiting: 0, skipped: 0, review: 0 };
        group.total += row.maximum;
        if (row.action === 'skip') group.skipped++;
        else if (row.points == null) group.waiting++;
        else {
            group.cents += Math.round(row.points * 100);
            if (row.points < row.maximum) group.review++;
        }
        groups.set(label, group);
    }
    list.replaceChildren();
    for (const [label, group] of groups) {
        const item = element('div', '', 'skill');
        const details = [];
        if (group.waiting) details.push(group.waiting + ' ungraded');
        if (group.review) details.push(group.review + ' to review');
        if (group.skipped) details.push(group.skipped + ' skipped');
        const bar = element('progress');
        bar.setAttribute('aria-hidden', 'true');
        bar.max = group.total;
        if (group.waiting) bar.hidden = true;
        else bar.value = group.cents / 100;
        item.append(element('strong', label), element('span', details.join(' · ') || 'Full credit', 'hint'),
            element('strong', group.waiting ? '—' : group.cents / 100 + ' / ' + group.total + ' pts', 'mono'), bar);
        list.append(item);
    }
    return groups.size > 0;
}

function showDetails(report) {
    const rows = report.answers.map((row, index) => {
        const question = metadata?.[index];
        if (!question || row.question !== question.question) return row;
        return { ...row, type: question.type, difficulty: question.difficulty };
    });
    const visible = [];
    for (const [button, group, list, category] of breakdowns) {
        const available = plot(rows, byId(list), category);
        byId(button).hidden = byId(group).hidden = !available;
        if (available) visible.push(button);
    }
    byId('analysis').hidden = !visible.length;
    byId('breakdowns').hidden = visible.length < 2;
    selectBreakdown(visible.includes(selected) ? selected : visible[0]);
    byId('review').hidden = false;
    rows.forEach(renderAnswer);
    updateExpandButton();
}

function clearReport() {
    summary.hidden = byId('analysis').hidden = byId('review').hidden = true;
    for (const key of ['points', 'completion', 'coverage']) byId(key).textContent = '';
    container.replaceChildren();
    reviews.length = 0;
    latest = null;
}

function showReport(report) {
    byId('loading').hidden = true;
    status.textContent = dateLabel(report.submittedAt);
    if (!report.answers.length) {
        state.textContent = 'No answers in this report';
        clearReport();
        grading.textContent = 'Choose another interview from your history.';
        retry.hidden = true;
        return;
    }
    summary.hidden = false;
    const final = Number.isFinite(report.score);
    const legacy = report.questionSource === 'legacy';
    const completion = byId('completion');
    completion.replaceChildren(icon(final ? 'done' : report.pending ? 'wave' : 'alert'),
        element('span', final ? 'Completed' : legacy ? 'Unscored' : 'Answers saved'));
    state.textContent = legacy ? 'Earlier interview' : report.pending ? 'Grading in progress' :
        !final ? 'Grading unavailable' : 'Practice score';
    byId('score').textContent = final ? report.score + '%' : '—';
    const arc = byId('arc');
    arc.style.strokeDashoffset = String(final ? 100 - report.score : 100);
    arc.style.visibility = final && report.score > 0 ? 'visible' : 'hidden';
    arc.classList.toggle('scored', final);
    byId('answered').textContent = report.answered ?? '—';
    byId('skipped').textContent = report.skipped ?? '—';
    byId('points').textContent = report.maximum && report.earned != null ?
        report.earned + ' of ' + report.maximum + ' points earned' + (final ? '' : ' so far') :
        'Earlier interview · no scoring rubric';
    byId('coverage').textContent = legacy ? '' : final ?
        'Your score includes all questions. Skips earn zero.' :
        (report.pending || 0) + ' pending · ' + (report.failed || 0) + ' unavailable. A final score requires all grades.';
    const origin = {
        gemini: 'AI feedback is for practice and may contain errors.',
        general: 'General set · short answers checked against accepted responses.',
        bank: 'Local set · short answers checked against accepted responses.',
        fallback_bank: 'AI unavailable. Local short-answer grading used.',
        fallback_general: 'AI unavailable. General short-answer grading used.',
        legacy: 'Previous interviews have no stored grading criteria.'
    };
    grading.textContent = report.answers.some(answer => answer.error === 'daily_limit') ?
        'Your answers are saved. The daily AI limit has been reached. Retry grading after midnight UTC.' :
        origin[report.questionSource] || '';
    latest = report;
    showDetails(report);
    printButton.disabled = Boolean(report.pending) || !final;
    requeue = Boolean(report.retryable);
    retry.hidden = !requeue;
    retry.textContent = 'Retry unavailable grades';
}

// Never delay showing a grade or starting the grading queue for optional labels.
async function loadMetadata() {
    try {
        const snapshot = await api(path);
        metadata = snapshot.questions.map(({ question, type, difficulty }) => ({ question, type, difficulty }));
    } catch {
        return; // Topic scores and the original review remain available.
    }
    if (latest) showDetails(latest);
}

async function load(restore = false) {
    if (loading) return;
    loading = true;
    retry.disabled = printButton.disabled = true;
    resume.hidden = true;
    printStatus.textContent = '';
    try {
        if (requeue) await api(path + '/retry-grading', {});
        let report = await api(path + '/report');
        showReport(report);
        if (report.id === id && !metadata && report.answers.length) void loadMetadata();
        // A worker may already own a lease. Never poll continuously.
        for (let i = 0; report.pending && i < 10; i++) {
            const response = await api(path + '/grade', {});
            report = await api(path + '/report');
            showReport(report);
            if (!response.processed) break;
        }
        if (report.pending) {
            requeue = false;
            retry.hidden = false;
            retry.textContent = 'Refresh pending grades';
        }
    } catch (err) {
        requeue = false;
        const incomplete = err.status === 409;
        state.textContent = incomplete ? 'Interview incomplete' : 'Report unavailable';
        grading.textContent = err.message;
        resume.hidden = !incomplete;
        resume.href = '/interview.html?id=' + id;
        retry.hidden = incomplete || err.status === 404;
        retry.textContent = 'Refresh report';
        if (err.status === 404 || incomplete) {
            clearReport();
            status.textContent = '';
        }
    } finally {
        byId('loading').hidden = true;
        retry.disabled = loading = false;
        if (restore) state.focus();
    }
}

retry.addEventListener('click', () => load(true));
await load();
