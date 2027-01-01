import { api, startPage } from './api.js';

let questions = [], curr = 0, recognition, micOn = false, timerInt, secs = 0, audioCtx, analyser, dataArray;
await startPage();
const submit = document.getElementById('submitBtn');
const skip = document.getElementById('skipBtn');
const mic = document.getElementById('micBtn');
submit.disabled = skip.disabled = mic.disabled = true;
submit.addEventListener('click', () => sendAnswer(false));
skip.addEventListener('click', () => sendAnswer(true));
mic.addEventListener('click', toggleMic);

async function loadQuestions() {
    const skills = JSON.parse(sessionStorage.getItem('candidate_skills') || '[]');
    if (!skills.length) {
        location.replace('/selection.html');
        return;
    }
    loadSkills();
    try {
        const cached = sessionStorage.getItem('active_questions');
        questions = cached ? JSON.parse(cached) : await api('generate-questions', {
            skills, persona: sessionStorage.getItem('session_persona') || 'Formal'
        });
        sessionStorage.setItem('active_questions', JSON.stringify(questions));
        curr = Number(sessionStorage.getItem('active_index') || 0);
        render();
    } catch (err) {
        document.getElementById('qDisplay').textContent = err.message + ' Reload to retry.';
    }
}

function render() {
    if (curr >= questions.length) return finish();
    sessionStorage.setItem('active_index', curr); // Save progress

    const q = questions[curr];
    document.getElementById('qDisplay').innerText = q.question;
    document.getElementById('qCount').innerText = `SEQ ${String(curr + 1).padStart(2, '0')} / ${questions.length}`;
    document.getElementById('ansInput').value = "";
    document.getElementById('ansInput').placeholder = "Press Microphone to Start Speaking...";

    if (window.speechSynthesis) {
        window.speechSynthesis.cancel();
        const u = new SpeechSynthesisUtterance(q.question);
        u.rate = 1.05; u.pitch = 0.9;
        window.speechSynthesis.speak(u);
    }

    mic.disabled = !recognition || !audioCtx;
    startTimer();
    const sb = document.getElementById('submitBtn'), sk = document.getElementById('skipBtn');
    sb.disabled = false; sb.innerText = "COMMIT RESPONSE";
    sk.disabled = false; sk.innerText = "SKIP_SEGMENT";
}

async function sendAnswer(skipped) {
    if (skip.disabled || (!skipped && submit.disabled)) return;
    const input = document.getElementById('ansInput');
    const answer = skipped ? 'SKIPPED' : input.value.trim();
    if (!answer) {
        triggerAlert('Please answer or skip.');
        return;
    }
    if (micOn) toggleMic();
    const item = questions[curr];
    input.readOnly = submit.disabled = skip.disabled = mic.disabled = true;
    try {
        await api('evaluate-answer', {
            question: item.question,
            userAnswer: answer,
            expectedAnswer: item.answer
        });
    } catch (err) {
        triggerAlert(err.message);
        return;
    } finally {
        input.readOnly = submit.disabled = skip.disabled = false;
        mic.disabled = !recognition || !audioCtx;
    }
    curr++;
    render();
}

function finish() {
    sessionStorage.removeItem('active_questions');
    sessionStorage.removeItem('active_index');
    window.location.href = "result.html";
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

function loadSkills() {
    let s = ["General"];
    try { const raw = sessionStorage.getItem('candidate_skills'); if (raw) s = JSON.parse(raw); } catch (e) { }
    const container = document.getElementById('skillContainer');
    container.replaceChildren();
    for (const skill of s) {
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
        let s = ""; for (let i = e.resultIndex; i < e.results.length; ++i) if (e.results[i].isFinal) s += e.results[i][0].transcript + " ";
        const el = document.getElementById('ansInput'); el.value += s; el.scrollTop = el.scrollHeight;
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
loadQuestions();
initMedia().then(() => {
    mic.disabled = skip.disabled || !recognition || !audioCtx;
});
