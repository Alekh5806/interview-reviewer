import { action, bindAutoRead } from './ui.js';
import { monitor } from './presence.js';

// Each operation owns its callbacks. Discard late permission grants and transcripts.
export function practiceTools(input) {
    const byId = id => document.getElementById(id);
    const mic = byId('micBtn'), camera = byId('camera'), video = byId('videoFeed');
    const reader = byId('read'), speech = window.speechSynthesis;
    const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    const devices = window.navigator?.mediaDevices;
    const canRead = Boolean(speech && window.SpeechSynthesisUtterance);
    let locked = true, preview = null, dictation = null, reading = null, paused = false;
    let timeout, startTimeout, prompt = '', pendingRead = false;
    const autoRead = byId('autoRead');
    bindAutoRead(autoRead, enabled => {
        if (!enabled) {
            pendingRead = false;
            stopReading();
            status('read', '');
        } else if (!dictation && !reading) {
            speakQuestion();
        }
    });
    if (!canRead) autoRead.checked = false;
    function update() {
        mic.disabled = locked || !Recognition;
        camera.disabled = (locked && !preview) || !devices?.getUserMedia;
        autoRead.disabled = reader.disabled = locked || !canRead;
        action(mic, dictation ? 'Stop dictation' : 'Dictate in English', dictation ? 'stop' : 'mic');
        action(reader, reading ? paused ? 'Resume reading' : 'Pause reading' : 'Read aloud',
            reading ? paused ? 'play' : 'pause' : 'sound');
        action(camera, preview ? preview.stream ? 'Turn off camera' : 'Cancel camera' : 'Enable camera',
            preview ? 'cameraOff' : 'camera');
        byId('live').classList.toggle('good', Boolean(preview?.stream));
        byId('cameraEmpty').hidden = !video.hidden;
        byId('live').textContent = preview?.stream ? 'Live' : 'Off';
    }
    function status(id, text) {
        byId(id + 'Status').textContent = text;
        if (id === 'mic') mic.classList.toggle('listening', text.startsWith('Listening'));
    }
    if (!Recognition) status('mic', 'Dictation unavailable in this browser. You can type your answer.');
    if (!devices?.getUserMedia) status('camera', 'Camera preview unavailable.');
    if (!canRead) status('read', 'Read-aloud unavailable.');

    function hidePreview(message = '') {
        const stream = preview?.stream;
        preview?.stop?.();
        preview = null;
        video.hidden = true;
        video.srcObject = null;
        stream?.getTracks().forEach(track => track.stop());
        if (devices?.getUserMedia) status('camera', message);
        update();
    }

    camera.addEventListener('click', async () => {
        if (preview) return hidePreview();
        const request = {};
        preview = request;
        status('camera', 'Waiting for camera access…');
        update();
        try {
            const stream = await devices.getUserMedia({ video: true, audio: false });
            if (preview !== request) {
                stream.getTracks().forEach(track => track.stop());
                return;
            }
            request.stream = stream;
            stream.getTracks().forEach(track => track.addEventListener('ended', () => {
                if (preview === request) hidePreview('Camera disconnected.');
            }));
            video.srcObject = stream;
            video.hidden = false;
            update();
            await video.play();
            if (preview !== request) return;
            request.stop = monitor(video);
            const label = stream.getTracks()[0]?.label || '';
            status('camera', /virtual|obs studio|manycam|snap camera|xsplit/i.test(label) ?
                'The camera name suggests a virtual source. Select your physical camera if available.' : '');
        } catch (error) {
            if (preview === request) hidePreview(error.name === 'NotAllowedError' ?
                'Camera permission denied. You can continue without it.' : 'Camera unavailable. Try again later.');
        }
    });

    function stopReading(message = '') {
        if (!reading) return;
        clearTimeout(startTimeout);
        reading = null;
        paused = false;
        try {
            speech.cancel();
            if (speech.paused) speech.resume();
        } catch { /* A failed speech engine must never prevent typing or dictation. */ }
        status('read', message);
        update();
    }

    function stopDictation(message = '') {
        if (!dictation) return;
        const active = dictation;
        dictation = null;
        clearTimeout(timeout);
        try { active.abort(); } catch { /* Some engines reject abort after ending. */ }
        status('mic', message);
        update();
    }

    function speakQuestion() {
        if (!canRead || locked || dictation || document.hidden) return;
        const text = prompt || byId('qDisplay').textContent;
        if (!text) return;
        const unavailable = 'Audio couldn’t start. Select Read aloud to try again, or continue typing.';
        try {
            const utterance = new window.SpeechSynthesisUtterance(text);
            reading = utterance;
            utterance.lang = 'en-US';
            const local = speech.getVoices?.().find(voice => voice.localService && /^en(-|$)/i.test(voice.lang));
            if (local) utterance.voice = local;
            utterance.onstart = () => {
                if (reading === utterance) clearTimeout(startTimeout);
            };
            utterance.onend = () => { if (reading === utterance) stopReading(); };
            utterance.onerror = () => { if (reading === utterance) stopReading(unavailable); };
            status('read', '');
            update();
            // Some browsers silently block speech until the user interacts with the page.
            startTimeout = setTimeout(() => {
                if (reading === utterance && !paused && !speech.speaking) stopReading(unavailable);
            }, 5000);
            speech.speak(utterance);
        } catch {
            stopReading();
            status('read', unavailable);
        }
    }

    function readQuestion(text) {
        stopReading();
        prompt = text.trim();
        pendingRead = false;
        if (!canRead) return;
        status('read', '');
        if (!autoRead.checked || locked || dictation) return;
        if (document.hidden) pendingRead = true;
        else speakQuestion();
    }

    reader.addEventListener('click', () => {
        if (locked || !canRead) return;
        stopDictation('Dictation stopped.');
        if (!reading) return speakQuestion();
        try {
            if (paused) speech.resume();
            else speech.pause();
            paused = !paused;
            status('read', paused ? 'Reading paused.' : '');
            update();
        } catch {
            stopReading('Unable to pause or resume. Select Read aloud to restart.');
        }
    });

    mic.addEventListener('click', () => {
        if (dictation) return stopDictation('Dictation stopped. Review the text before submitting.');
        stopReading();
        try {
            const session = new Recognition();
            dictation = session;
            session.lang = 'en-US';
            session.continuous = true;
            session.interimResults = false;
            let heard = false;
            function watchSilence() {
                clearTimeout(timeout);
                timeout = setTimeout(() => {
                    if (dictation === session) stopDictation('No recent speech. Restart dictation or keep typing.');
                }, 20000);
            }
            session.onstart = () => {
                if (dictation !== session) return;
                status('mic', 'Listening for English speech…');
                watchSilence();
            };
            session.onresult = event => {
                if (session !== dictation || locked) return;
                for (let i = event.resultIndex; i < event.results.length; i++) {
                    const result = event.results[i];
                    if (!result.isFinal) continue;
                    const words = result[0].transcript.trim();
                    if (!words) continue;
                    const next = input.value + (/\S$/.test(input.value) ? ' ' : '') + words;
                    if (next.length > 10000) return stopDictation('Dictation stopped. This phrase exceeds the answer limit.');
                    heard = true;
                    input.value = next;
                    input.dispatchEvent(new Event('input'));
                    watchSilence();
                }
            };
            session.onerror = event => {
                if (dictation !== session) return;
                const errors = {
                    'no-speech': 'No speech detected.',
                    'not-allowed': 'Microphone permission denied.',
                    'audio-capture': 'Microphone unavailable.',
                    network: 'Speech service unavailable.'
                };
                stopDictation((errors[event.error] || 'Dictation unavailable.') + ' You can keep typing.');
            };
            session.onend = () => {
                if (dictation === session) stopDictation(heard ? 'Dictation finished. Review your text.' :
                    'No speech detected. You can keep typing.');
            };
            status('mic', 'Waiting for microphone access…');
            update();
            session.start();
        } catch {
            stopDictation();
            status('mic', 'Dictation unavailable. You can keep typing.');
        }
    });

    function stop() {
        stopDictation();
        stopReading();
        hidePreview();
    }
    window.addEventListener('pagehide', stop);
    document.addEventListener('visibilitychange', () => {
        if (document.hidden) stop();
        else if (pendingRead) readQuestion(prompt);
    });
    update();
    return {
        lock(value) {
            locked = value;
            if (locked) {
                stopDictation();
                stopReading();
            }
            update();
        },
        readQuestion,
        closeCamera: hidePreview,
        stop
    };
}
