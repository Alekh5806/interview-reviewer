import { action, icon } from './ui.js';
import { api, startPage } from './api.js';

const { mode } = await startPage(true);
const byId = id => document.getElementById(id);
const form = byId('loginForm');
const button = byId('loginBtn');
const error = byId('error-msg');
const local = mode === 'local';
const dob = byId('dob');
byId('loginHint').textContent = local ? 'Use your local practice account.' : 'Use your invited institution account.';
if (local) {
    byId('localFields').hidden = false;
    byId('reveal').addEventListener('click', event => {
        const reveal = dob.type === 'password';
        dob.type = reveal ? 'text' : 'password';
        event.currentTarget.replaceChildren(icon(reveal ? 'hide' : 'eye'));
        event.currentTarget.setAttribute('aria-label', (reveal ? 'Hide' : 'Show') + ' date of birth');
    });
} else {
    byId('localFields').remove();
    action(button, 'Sign in with your institution', 'arrow', true);
    if (location.search) error.textContent = 'Sign-in failed. Check your invitation or try again.';
}
form.hidden = false;
form.addEventListener('submit', async event => {
    event.preventDefault();
    if (button.disabled) return;
    button.disabled = true;
    button.setAttribute('aria-busy', 'true');
    button.textContent = 'Signing in…';
    error.textContent = '';
    try {
        const credentials = local ? { enrollment: byId('enrollment').value.trim(), dob: dob.value } : {};
        const data = await api('login', credentials);
        location.assign(data.redirect || '/selection.html');
    } catch (err) {
        error.textContent = err.message;
        button.disabled = false;
        button.setAttribute('aria-busy', 'false');
        action(button, local ? 'Sign in' : 'Sign in with your institution', 'arrow', true);
        error.focus();
    }
});

// Illustrative content is confined to the public example, separate from real sessions.
const preview = ['sampleTopic', 'sampleQ', 'sampleA', 'sampleTip'].map(byId);
const examples = [
    preview.map(node => node.textContent),
    ['Python', 'How would you remove duplicates without changing order?',
        'I’d use list(dict.fromkeys(items)) for hashable values.',
        'Explain how insertion order makes this work.'],
    ['Project experience', 'How did your team make releases safer?',
        'We rolled out each change to a small group and watched the error rate.',
        'Describe which signal would trigger a rollback.']
];
let current = 0;
function sample(delta) {
    current = (current + delta + examples.length) % examples.length;
    preview.forEach((node, index) => { node.textContent = examples[current][index]; });
    if (!matchMedia('(prefers-reduced-motion: reduce)').matches) {
        byId('sample').animate?.([{ opacity: .3, transform: 'translateY(4px)' }, { opacity: 1 }], { duration: 210 });
    }
}
byId('previousSample').onclick = () => sample(-1);
byId('nextSample').onclick = () => sample(1);
