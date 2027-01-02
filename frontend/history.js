import { api, startPage } from './api.js';
import { confirmAction, dateLabel, element, icon, notify } from './ui.js';

await startPage();
const byId = id => document.getElementById(id);
const list = byId('list');
const notice = byId('notice');
const previous = byId('previous');
const next = byId('next');
const states = {
    setup: ['Ready to start', 'violet'], active: ['In progress', 'cyan'], abandoned: ['Ended early', ''],
    submitted: ['Submitted', 'violet'], awaiting_evaluation: ['Grading', 'warning'],
    complete: ['Completed', 'good'], grading_failed: ['Grading unavailable', 'bad']
};
let current = 1, generation = 0;

// Fetch only the current page, at most two detail requests in flight at a time.
// Summaries omit progress and scores. Never run grading from the history screen.
async function details(queue, version) {
    while (version === generation && queue.length) {
        const { item, progress } = queue.shift();
        const finished = Boolean(item.submittedAt);
        try {
            const record = await api('attempts/' + item.id + (finished ? '/report' : ''));
            if (version !== generation) return;
            if (finished) {
                const score = Number.isFinite(record.score) ? ' · ' + record.score + '%' : '';
                progress.textContent = record.answered + ' answered · ' + record.skipped + ' skipped' + score;
            } else if (record.questions.length) {
                const count = record.questions.filter(question => question.action).length;
                progress.textContent = count + ' of ' + record.questions.length + ' questions completed';
            } else progress.textContent = '';
        } catch {
            progress.textContent = 'Details unavailable. Reload to retry.';
        }
    }
}

function row(item, queue) {
    const article = element('article');
    const info = element('div', '', 'info');
    const date = dateLabel(item.createdAt);
    const expiry = new Date(item.expiresAt * 1000).toLocaleDateString();
    const legacy = item.questionSource === 'legacy' && item.submittedAt;
    const [status, tone] = legacy ? ['Unscored', ''] : states[item.status] || [item.status, ''];
    const top = element('div', '', 'row');
    top.append(element('span', status, 'badge ' + tone), element('span', date, 'hint'));
    const progress = element('p', '', 'history-details');
    if (item.status !== 'setup') {
        progress.textContent = 'Loading details…';
        queue.push({ item, progress });
    }
    info.append(top, element('h2', item.skills.join(' · ')), progress,
        element('p', [item.persona, 'Expires ' + expiry].filter(Boolean).join(' · '), 'hint'));
    const actions = element('div', '', 'actions');
    const path = 'attempts/' + item.id;
    const unfinished = ['setup', 'active'].includes(item.status);
    if (item.status !== 'abandoned') {
        const label = item.status === 'setup' ? 'Start interview' : unfinished ? 'Resume interview' : 'View report';
        const link = element('a', label, unfinished ? 'btn primary' : 'btn');
        const screen = item.status === 'setup' ? 'instruction' : unfinished ? 'interview' : 'result';
        link.tabIndex = 0;
        link.setAttribute('aria-label', label + ' · ' + item.skills.join(', ') + ' · ' + date);
        link.href = '/' + screen + '.html?id=' + item.id;
        link.append(icon('arrow'));
        actions.append(link);
    }
    function action(label, title, warning, operation) {
        const button = element('button', label, label === 'Delete' ? 'ghost delete' : 'ghost');
        button.setAttribute('aria-label', label + ' · ' + item.skills.join(', ') + ' · ' + date);
        button.addEventListener('click', async () => {
            if (!await confirmAction(button, title, warning + ' ' + date + ' · ' + item.skills.join(', '), label)) return;
            button.disabled = true;
            try {
                await operation();
                notify(label === 'Delete' ? 'Interview deleted' : 'Interview ended');
                await load(current);
            } catch (error) {
                notice.textContent = error.message;
                button.disabled = false;
                notice.focus();
            }
        });
        actions.append(button);
    }
    if (unfinished) action('End early', 'End this interview?', 'You will not be able to resume this session.',
        () => api(path + '/abandon', {}));
    action('Delete', 'Delete this interview?', 'This permanently removes the interview, its drafts and answers.',
        () => api(path, { confirm: item.id }, 'DELETE'));
    article.append(info, actions);
    return article;
}

async function load(page, restore = true) {
    const version = ++generation;
    previous.disabled = next.disabled = true;
    notice.textContent = 'Loading interviews…';
    try {
        const data = await api('attempts?page=' + page);
        if (version !== generation) return;
        if (!data.items.length && page > 1) return load(page - 1);
        current = page;
        const queue = [];
        list.replaceChildren(...data.items.map(item => row(item, queue)));
        byId('empty').hidden = Boolean(data.items.length);
        notice.textContent = data.items.length ? 'Newest first · Starting a new interview keeps your previous work.'
            : '';
        byId('pager').hidden = current === 1 && !data.hasMore;
        byId('page').textContent = 'Page ' + current;
        previous.disabled = current === 1;
        next.disabled = !data.hasMore;
        void details(queue, version);
        void details(queue, version);
    } catch (error) {
        notice.textContent = error.message + ' Reload to try again.';
    }
    byId('historyLoading').hidden = true;
    if (restore) (notice.textContent ? notice : byId('emptyHeading')).focus();
}
previous.addEventListener('click', () => load(current - 1));
next.addEventListener('click', () => load(current + 1));
await load(1, false);
