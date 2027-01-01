import { api, attemptId, startPage } from './api.js';

await startPage();
const id = attemptId();
let source = "";
const base = 'attempts/' + id;
const submit = document.getElementById('submitBtn');
const skip = document.getElementById('skipBtn');
const mic = document.getElementById('micBtn');
const input = document.getElementById('ansInput');
const feedback = document.getElementById('saveState');
const retry = document.getElementById('retrySave');
let questions = [], curr = 0, busy = true, pending, debounce, saving = Promise.resolve();
let recognition, micOn = false, timerInt, secs = 0, audioCtx, analyser, dataArray;

function lock(value) {
    busy = input.readOnly = submit.disabled = skip.disabled = value;
    mic.disabled = value || !recognition || !audioCtx;
}

function show(message, canRetry = false) {
    feedback.textContent = message;
    retry.hidden = !canRetry;
}

function endpoint(item, operation) {
    return base + '/questions/' + item.id + '/' + operation;
}

async function loadQuestions() {
    lock(true);
    try {
        let attempt = await api(base);
        if (attempt.status === 'setup') attempt = await api(base + '/start', {});
        if (attempt.status === 'abandoned') return location.replace('/history.html');
        if (attempt.submittedAt) return finish();
        source = attempt.questionSource || 'legacy';
        questions = attempt.questions;
        curr = questions.findIndex(q => !q.action);
        if (curr < 0) return finish();
        loadSkills(attempt.skills);
        render();
    } catch (error) {
        document.getElementById('qDisplay').textContent = 'Unable to load your interview.';
        show(error.message, true);
    }
}

function render() {
    const q = questions[curr];
    if (!q) return finish();
    pending = null;
    document.getElementById('qDisplay').textContent = q.question;
    document.getElementById('qCount').textContent = 'Question ' + (curr + 1) + ' of ' + questions.length;
    const info = document.getElementById('questionInfo');
    const origin = { general: 'General practice', bank: 'Local practice', gemini: 'AI practice',
        fallback_general: 'AI unavailable · General practice', fallback_bank: 'AI unavailable · Local practice' };
    if (info) info.textContent = q.maximum ? [origin[source], q.topic, q.type, q.difficulty,
        q.maximum + ' pts', q.mode === 'exact' ? 'Give only the term or output' : 'Explain your reasoning'].join(' · ') : 'Earlier interview';
    input.value = q.draft;
    show(q.draft ? 'Saved draft restored' : 'Drafts save automatically');
    lock(false);
    startTimer();
    if (window.speechSynthesis) {
        window.speechSynthesis.cancel();
        const utterance = new SpeechSynthesisUtterance(q.question);
        utterance.rate = 1.05;
        window.speechSynthesis.speak(utterance);
    }
}

// Serialize autosaves so a delayed response cannot overwrite a newer revision.
function flushDraft() {
    clearTimeout(debounce);
    const item = questions[curr];
    const text = input.value;
    saving = saving.catch(() => {}).then(async () => {
        if (item.draft !== text) {
            const data = await api(endpoint(item, 'draft'), { text, revision: item.revision }, 'PUT');
            item.revision = data.revision;
            item.draft = text;
        }
        if (!busy && input.value === text) show('Draft saved');
    });
    return saving;
}

input.addEventListener('input', () => {
    if (busy) return;
    pending = null;
    show('Saving draft…');
    clearTimeout(debounce);
    debounce = setTimeout(() => flushDraft().catch(err => show('Draft not saved. ' + err.message, true)), 600);
});

async function sendAnswer(action) {
    if (busy || (action === 'answer' && submit.disabled)) return;
    if (action === 'answer' && !input.value.trim()) return show('Type an answer or select Skip.');
    if (micOn) toggleMic();
    const item = questions[curr];
    lock(true);
    show('Saving response…');
    try {
        // Keep the exact payload and request ID until the server acknowledges it.
        if (!pending || pending.action !== action) {
            await flushDraft();
            pending = { requestId: crypto.randomUUID(), action, revision: item.revision };
            if (action === 'answer') pending.answer = input.value;
        }
        await api(endpoint(item, 'submission'), pending, 'PUT');
    } catch (err) {
        lock(false);
        show('Save not confirmed. ' + err.message, true);
        return;
    }
    pending = null;
    curr++;
    render();
}

submit.addEventListener('click', () => sendAnswer('answer'));
skip.addEventListener('click', () => sendAnswer('skip'));
mic.addEventListener('click', toggleMic);
retry.addEventListener('click', () => {
    if (!questions[curr]) return loadQuestions();
    if (pending) return sendAnswer(pending.action);
    return flushDraft().catch(err => show('Draft not saved. ' + err.message, true));
});
document.getElementById('pause').addEventListener('click', async event => {
    event.preventDefault();
    if (!questions[curr]) return location.assign('/history.html');
    if (busy) return;
    if (micOn) toggleMic();
    lock(true);
    try {
        await flushDraft();
        location.assign('/history.html');
    } catch (err) {
        lock(false);
        show('Draft not saved. ' + err.message, true);
    }
});
window.addEventListener('beforeunload', event => {
    const q = questions[curr];
    if (q && input.value !== q.draft) {
        event.preventDefault();
        event.returnValue = true;
    }
});

function finish() {
    location.replace('/result.html?id=' + id);
}

function triggerAlert(msg) {
    const a = document.getElementById('alertBox');
    a.innerText = msg; a.style.display = "flex";
    setTimeout(() => { a.style.display = "none" }, 2000);
}

// --- STRICT POSTURE (CENTER OF MASS) ---
function trackPosture() {
    const v = document.getElementById('videoFeed'), cv = document.getElementById('procCtx'), ct = cv.getContext('2d'), camBox = document.getElementById('camBox');
    cv.width = 32; cv.height = 24;

    setInterval(() => {
        ct.drawImage(v, 0, 0, 32, 24);
        const d = ct.getImageData(0, 0, 32, 24);
        let xMass = 0, totalMass = 0, brightSum = 0;

        // Calculate Mass
        for (let y = 0; y < 24; y++) {
            for (let x = 0; x < 32; x++) {
                let i = (y * 32 + x) * 4;
                let b = (d.data[i] + d.data[i + 1] + d.data[i + 2]) / 3;
                brightSum += b;
                if (b > 30) { xMass += x * b; totalMass += b; }
            }
        }

        const lux = brightSum / (32 * 24);
        const lb = document.getElementById('lightBadge');
        lb.innerText = lux < 30 ? "LUX: LOW" : "LUX: OK";
        lb.style.color = lux < 30 ? "#ef4444" : "#6366f1";

        const pv = document.getElementById('postureVal'), sv = document.getElementById('subjectVal');
        let status = "OK";

        if (totalMass < 5000) {
            status = "MISSING"; sv.innerText = "NO SUBJECT"; sv.className = "metric-val warn"; triggerAlert("⚠️ RETURN TO FRAME");
        } else {
            const centerX = xMass / totalMass; // Ideal is 16
            // Strict: 14.5 to 17.5
            if (centerX < 14.5) {
                status = "OFF"; sv.innerText = "MOVE LEFT <<"; sv.className = "metric-val warn"; triggerAlert("⚠️ MOVE LEFT");
            } else if (centerX > 17.5) {
                status = "OFF"; sv.innerText = ">> MOVE RIGHT"; sv.className = "metric-val warn"; triggerAlert("⚠️ MOVE RIGHT");
            } else {
                sv.innerText = "CENTERED"; sv.className = "metric-val";
            }
        }

        if (status !== "OK") {
            pv.innerText = "FAIL"; pv.className = "metric-val warn"; camBox.classList.add('error-border');
        } else {
            pv.innerText = "OPTIMAL"; pv.className = "metric-val"; camBox.classList.remove('error-border');
        }
    }, 300);
}

async function initMedia() {
    try {
        const s = await navigator.mediaDevices.getUserMedia({ video: true, audio: true });
        document.getElementById('videoFeed').srcObject = s;
        audioCtx = new (window.AudioContext || window.webkitAudioContext)();
        analyser = audioCtx.createAnalyser();
        const src = audioCtx.createMediaStreamSource(s);
        src.connect(analyser);
        analyser.fftSize = 64;
        dataArray = new Uint8Array(analyser.frequencyBinCount);
        drawWave();
        trackPosture();
    } catch (e) { console.error(e) }
}

function loadSkills(skills) {
    const container = document.getElementById('skillContainer');
    container.replaceChildren();
    for (const skill of skills) {
        const tag = document.createElement('div');
        tag.className = 'tag';
        tag.textContent = skill;
        container.append(tag);
    }
}

function drawWave() {
    requestAnimationFrame(drawWave);
    analyser.getByteFrequencyData(dataArray);
    const c = document.getElementById('waveCanvas'), x = c.getContext('2d');
    c.width = c.offsetWidth; c.height = c.offsetHeight;
    x.clearRect(0, 0, c.width, c.height);
    const w = (c.width / dataArray.length) * 1.5;
    let l = (c.width - (dataArray.length * w)) / 2;
    for (let i = 0; i < dataArray.length; i++) {
        const v = dataArray[i], h = (v / 255) * 25;
        x.fillStyle = `rgba(99, 102, 241, ${v > 10 ? 0.9 : 0.2})`;
        x.beginPath(); x.arc(l, c.height / 2, h / 2 + 2, 0, Math.PI * 2); x.fill(); l += w + 2
    }
}

if ('webkitSpeechRecognition' in window) {
    recognition = new webkitSpeechRecognition();
    recognition.continuous = true; recognition.interimResults = true;
    recognition.onresult = (e) => {
        if (!micOn || busy) return;
        let s = ""; for (let i = e.resultIndex; i < e.results.length; ++i) if (e.results[i].isFinal) s += e.results[i][0].transcript + " ";
        const el = document.getElementById('ansInput'); el.value = (el.value + s).slice(0, 10000); el.dispatchEvent(new Event('input')); el.scrollTop = el.scrollHeight;
    }
}

function toggleMic() {
    const b = document.getElementById('micBtn'), sb = document.getElementById('submitBtn');
    if (!micOn) {
        recognition.start(); micOn = true; b.classList.add('active');
        if (audioCtx.state === 'suspended') audioCtx.resume();
        sb.disabled = true; sb.innerText = "RECORDING...";
    } else {
        recognition.stop(); micOn = false; b.classList.remove('active');
        sb.disabled = false; sb.innerText = "COMMIT RESPONSE";
    }
}

function startTimer() {
    clearInterval(timerInt); secs = 0;
    timerInt = setInterval(() => {
        secs++;
        const m = Math.floor(secs / 60).toString().padStart(2, '0'), s = (secs % 60).toString().padStart(2, '0');
        document.getElementById('timer').innerText = `${m}:${s}`
    }, 1000)
}

function initMatrix() {
    const c = document.getElementById('codeCanvas'), x = c.getContext('2d');
    c.width = window.innerWidth; c.height = window.innerHeight;
    const d = Array(Math.floor(c.width / 20)).fill(1);
    setInterval(() => {
        x.fillStyle = "rgba(7, 11, 20, 0.1)"; x.fillRect(0, 0, c.width, c.height);
        x.fillStyle = "#1e293b"; x.font = "14px monospace";
        d.forEach((y, i) => {
            x.fillText(Math.random() > 0.5 ? "1" : "0", i * 20, y * 20);
            if (y * 20 > c.height && Math.random() > 0.99) d[i] = 0; d[i]++
        })
    }, 50)
}

initMatrix();
await loadQuestions();
if (questions[curr]) {
    initMedia().then(() => { mic.disabled = busy || !recognition || !audioCtx; });
}
