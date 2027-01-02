import { action, bindAutoRead } from './ui.js';
import { api, attemptId, startPage } from './api.js';

await startPage();
const id = attemptId();
const button = document.getElementById('begin');
const topics = document.getElementById('topics');

const narration = document.getElementById('autoRead');
if (window.speechSynthesis && window.SpeechSynthesisUtterance) {
    bindAutoRead(narration);
    document.getElementById('narrationChoice').hidden = false;
}

async function prepare() {
    button.disabled = true;
    try {
        const attempt = await api('attempts/' + id);
        if (attempt.submittedAt) return location.replace('/result.html?id=' + id);
        if (attempt.status === 'abandoned') return location.replace('/history.html');
        topics.textContent = attempt.skills.join(' · ');
        const active = attempt.status === 'active';
        action(button, active ? 'Resume interview' : 'Start interview', 'arrow', true);
        const mode = attempt.useAI && (!active || attempt.questionSource === 'gemini');
        document.getElementById('format').textContent += mode ?
            ' Explain your reasoning. Gemini receives your submitted answers for feedback.' :
            ' Give just the requested term, formula or output. Local grading checks accepted short answers.';
        button.onclick = () => location.assign('/interview.html?id=' + id);
    } catch (error) {
        topics.textContent = error.message;
        button.textContent = 'Retry loading';
        button.onclick = prepare;
    } finally {
        button.disabled = false;
    }
}
await prepare();
