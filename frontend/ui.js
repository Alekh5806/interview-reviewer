// UI helpers always handle server and candidate content as plain text.
export function element(tag, text = '', className = '') {
    const node = document.createElement(tag);
    node.className = className;
    node.textContent = text;
    return node;
}

export function icon(name) {
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('aria-hidden', 'true');
    svg.setAttribute('class', 'icon');
    const use = document.createElementNS(ns, 'use');
    use.setAttribute('href', '/assets/icons.svg#' + name);
    svg.append(use);
    return svg;
}

export function action(button, text, symbol, trailing = false) {
    const children = [icon(symbol), element('span', text)];
    button.replaceChildren(...(trailing ? children.reverse() : children));
}

// Only the sound preference is shared between the briefing and studio in this tab.
export function bindAutoRead(input, onChange) {
    input.checked = true;
    try { input.checked = sessionStorage.getItem('reviewer_auto_read') !== 'off'; }
    catch { /* Keep the default if storage is unavailable. */ }
    input.addEventListener('change', () => {
        try { sessionStorage.setItem('reviewer_auto_read', input.checked ? 'on' : 'off'); }
        catch { /* The current screen still honors the control. */ }
        onChange?.(input.checked);
    });
}

let toastTimer;
export function notify(message) {
    const toast = document.getElementById('toast');
    toast.textContent = message;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { toast.textContent = ''; }, 3500);
}

export function confirmAction(trigger, title, message, label) {
    const dialog = document.createElement('dialog');
    dialog.setAttribute('aria-labelledby', 'confirmTitle');
    dialog.setAttribute('aria-describedby', 'confirmText');
    const heading = element('h2', title);
    heading.id = 'confirmTitle';
    const copy = element('p', message);
    copy.id = 'confirmText';
    const controls = element('div', '', 'actions');
    const cancel = element('button', 'Cancel');
    const accept = element('button', label, 'danger');
    cancel.autofocus = true;
    cancel.onclick = () => dialog.close();
    accept.onclick = () => dialog.close('confirmed');
    controls.append(cancel, accept);
    dialog.append(heading, copy, controls);
    document.body.append(dialog);
    return new Promise(resolve => {
        dialog.addEventListener('close', () => {
            dialog.remove();
            trigger.focus();
            resolve(dialog.returnValue === 'confirmed');
        }, { once: true });
        dialog.showModal();
    });
}

export function dateLabel(value) {
    if (!value) return '';
    const date = new Date(value * 1000);
    return Number.isNaN(date.valueOf()) ? '' :
        date.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
}

export function questionTags(container, { type, difficulty, topic, maximum }) {
    container.replaceChildren();
    if (type) {
        const kind = element('span', '', 'category');
        kind.append(icon(type === 'code' ? 'code' : 'book'),
            element('span', type === 'code' ? 'Code reasoning' : 'Theory'));
        container.append(kind);
    }
    if (topic) container.append(element('span', topic, 'topic'));
    if (difficulty) container.append(element('span', difficulty[0].toUpperCase() + difficulty.slice(1),
        'badge ' + difficulty.toLowerCase()));
    if (maximum) container.append(element('span', maximum + ' pts', 'value mono'));
}

const languages = new Map(Object.entries({
    py: 'Python', python: 'Python', js: 'JavaScript', javascript: 'JavaScript',
    ts: 'TypeScript', typescript: 'TypeScript', java: 'Java', c: 'C', cpp: 'C++',
    'c++': 'C++', cs: 'C#', csharp: 'C#', 'c#': 'C#', sql: 'SQL', html: 'HTML',
    css: 'CSS', go: 'Go', rust: 'Rust', pseudocode: 'Pseudocode', expression: 'Expression', code: 'Code'
}));

// Color text nodes only. Keep the original whitespace and never execute or repair a bug.
function highlight(line, language) {
    const row = element('span', '', 'source-line');
    const tokens = /(?<string>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\x60(?:\\.|[^\x60\\])*\x60)|(?<comment>\/\/|--|#)|(?<number>\b\d+(?:\.\d+)?\b)|(?<keyword>\b(?:and|or|not|as|in|is|const|def|let|var|if|elif|else|for|while|try|except|catch|throw|new|return|true|false|class|function|public|private|static|int|boolean|double|string|void|from|import|select|where|join|on|group by|order by|having|limit|update|set|insert|into|values|null|none)\b)|(?<call>\b\w+(?=\())/gi;
    let offset = 0;
    for (const token of line.matchAll(tokens)) {
        const kind = Object.keys(token.groups).find(key => token.groups[key]);
        if (kind === 'comment') {
            const marker = language === 'Python' ? '#' : language === 'SQL' ? '--' : '//';
            if (token[0] !== marker) continue;
            row.append(line.slice(offset, token.index), element('span', line.slice(token.index), 'comment'));
            return row;
        }
        row.append(line.slice(offset, token.index), element('span', token[0], kind));
        offset = token.index + token[0].length;
    }
    row.append(line.slice(offset));
    return row;
}

function snippet(source, tag) {
    const language = languages.get(tag.toLowerCase()) || tag || 'Code';
    const pre = element('pre', '', 'snippet');
    pre.tabIndex = 0;
    pre.setAttribute('aria-label', language);
    const code = element('code');
    source.split('\n').forEach((line, i) => {
        if (i) code.append('\n');
        code.append(highlight(line, language));
    });
    pre.append(code);
    return pre;
}

// Previously saved interviews may have inline or unmarked examples.
function legacyExample(text, blocks) {
    const inline = text.replace(/\x60([^\x60\n]+)\x60/g, (_, source) => {
        if (!/[\s()[\]{};=<>]/.test(source)) return _;
        blocks.push({ source, tag: '' });
        return 'the code below';
    });
    if (blocks.length) return inline;
    const query = inline.match(/\bSELECT .+? FROM \w+(?= return\?)/i);
    if (query) {
        blocks.push({ source: query[0], tag: 'sql' });
        return inline.replace(query[0], 'this query');
    }
    const match = inline.match(/^(.+?[?:])[ \t]*(?:\r?\n)?([\s\S]+)$/) ||
        inline.match(/^(.+?)\r?\n([\s\S]+)$/) ||
        inline.match(/^(.*?\bof) ((?:print|System\.out\.println|console\.log)\(.*\)|\d+ \/ \d+)\?$/i);
    if (!match) return inline;
    let [, prompt, source] = match;
    if (!inline.includes('\n') && !/[();={}]|^select\s|^\d+ \/ \d+$/i.test(source)) return inline;
    const tag = /System\.out\./.test(source) ? 'java' : /\bprint\(/.test(source) ? 'python' : '';
    // Only expand known statement boundaries in the old, single-line bank samples.
    if (tag && !source.includes('\n') && !/['"\x60]|\/\/|#|\bfor\b/.test(source)) {
        source = source.replace(/; +(?=System\.out\.|print\(|int\b)/g, ';\n');
    }
    blocks.push({ source, tag });
    return prompt.endsWith(' of') ? prompt + ' the code below?' : prompt;
}

export function questionText(node, text, type, samples = null) {
    samples?.replaceChildren();
    const blocks = [];
    let prompt = text.replace(/\x60{3}([\w+#.-]*)[ \t]*\r?\n([\s\S]*?)\x60{3}/g,
        (_, tag, source) => {
            blocks.push({ source: source.replace(/\r?\n$/, ''), tag });
            return '\n';
        });
    if (!blocks.length && type === 'code') prompt = legacyExample(text, blocks);
    prompt = prompt.trim() || 'Explain the code below.';
    const parts = prompt.split(/\x60([^\x60\n]+)\x60/g);
    if (parts.length === 1) node.textContent = prompt;
    else node.replaceChildren(...parts.map((part, i) => i % 2 ? element('code', part, 'inline-code') : part));
    for (const { source, tag } of blocks) (samples || node).append(snippet(source, tag));
    return blocks.map(block => block.source).join('\n\n');
}
