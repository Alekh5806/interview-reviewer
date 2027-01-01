import { api, startPage } from './api.js';

await startPage();
const list = document.getElementById('list');
const notice = document.getElementById('notice');
const previous = document.getElementById('previous');
const next = document.getElementById('next');
const labels = {
    setup: 'Ready to start', active: 'In progress', abandoned: 'Ended early',
    submitted: 'Submitted', awaiting_evaluation: 'Saved · grading pending',
    complete: 'Complete', grading_failed: 'Saved · grading unavailable'
};
let current = 1;

function node(tag, text, className = '') {
    const el = document.createElement(tag);
    el.className = className;
    el.textContent = text;
    return el;
}

function row(item) {
    const article = document.createElement('article');
    const info = document.createElement('div');
    const date = new Date(item.createdAt * 1000).toLocaleString();
    const expiry = new Date(item.expiresAt * 1000).toLocaleDateString();
    info.append(node('p', labels[item.status], 'state'), node('h2', item.skills.join(' · ')),
        node('p', item.persona + ' · ' + date), node('p', 'Expires ' + expiry));
    const actions = node('div', '', 'actions');
    const path = 'attempts/' + item.id;
    const unfinished = ['setup', 'active'].includes(item.status);
    if (item.status !== 'abandoned') {
        const link = node('a', unfinished ? 'Resume' : 'View report');
        const screen = item.status === 'setup' ? 'instruction' : unfinished ? 'interview' : 'result';
        link.href = '/' + screen + '.html?id=' + item.id;
        actions.append(link);
    }
    function action(label, warning, operation) {
        const button = node('button', label, label === 'Delete' ? 'delete' : '');
        button.addEventListener('click', async () => {
            if (!confirm(warning + '\n' + date + ' · ' + item.skills.join(', '))) return;
            button.disabled = true;
            try {
                await operation();
                await load(current);
            } catch (error) {
                notice.textContent = error.message;
                button.disabled = false;
            }
        });
        actions.append(button);
    }
    if (unfinished) action('End early', 'End this interview? You will not be able to resume it.',
        () => api(path + '/abandon', {}));
    action('Delete', 'Permanently delete this interview, its drafts and answers?',
        () => api(path, { confirm: item.id }, 'DELETE'));
    article.append(info, actions);
    return article;
}

async function load(page) {
    previous.disabled = next.disabled = true;
    try {
        const data = await api('attempts?page=' + page);
        if (!data.items.length && page > 1) return load(page - 1);
        current = page;
        list.replaceChildren(...data.items.map(row));
        notice.textContent = data.items.length ? 'Newest first. Starting another interview keeps your previous work.'
            : 'No saved interviews yet. Start an interview to see it here.';
        document.getElementById('page').textContent = 'Page ' + current;
        previous.disabled = current === 1;
        next.disabled = !data.hasMore;
    } catch (error) {
        notice.textContent = error.message + ' Reload to try again.';
    }
}
previous.addEventListener('click', () => load(current - 1));
next.addEventListener('click', () => load(current + 1));
await load(1);
