// These are camera coaching cues, not identity, attention or attendance decisions.
export function coach() {
    let closedAt, previous, task = null;
    function challenge(direction, now) {
        task = { direction, step: 0, frames: 0, start: now };
    }
    function observe(sample, now) {
        let prompt = '';
        if (previous != null && now - previous > 1200) {
            if (task) prompt = 'Tracking interrupted. Try the check again.';
            closedAt = undefined;
            task = null;
        }
        previous = now;
        const { count, x, y, height, blink, tilt } = sample;
        const single = count === 1;
        const centered = single && Math.abs(x - 0.5) <= .13 && Math.abs(y - 0.49) <= .16;
        const framing = !single ? '—' : !centered ? 'Move to center' :
            height < .24 ? 'Move closer' : height > .8 ? 'Move back' : 'Centered';
        if (!single || blink == null || blink < .58) closedAt = undefined;
        else closedAt ??= now;
        const eyes = !single || blink == null ? '—' :
            closedAt == null ? 'Open' : now - closedAt >= 2000 ? 'Closed for 2s+' : 'Blink';
        if (task) {
            const side = task.direction > 0 ? 'left' : 'right';
            if (now - task.start > 25000) {
                task = null;
                prompt = 'Time elapsed. Try the movement check again.';
            } else if (!single || blink == null) {
                task = null;
                prompt = 'Need one visible face. Restart the check when ready.';
            } else {
                const upright = centered && Math.abs(tilt) < .13;
                const match = [upright && blink < .28, tilt * task.direction > .24, upright && blink < .28,
                    upright && blink > .58, upright && blink < .28][task.step];
                task.frames = match ? task.frames + 1 : 0;
                if (task.frames >= (task.step === 3 ? 2 : 3)) {
                    task.frames = 0;
                    task.step++;
                }
                prompt = ['Center your face and look ahead.', 'Tilt your head toward the ' + side + ' of the preview.',
                    'Return to the center.', 'Close both eyes briefly.', 'Open your eyes.',
                    'Movement detected. This does not verify identity.'][task.step];
                if (task.step === 5) task = null;
            }
        }
        return { face: single ? 'One face' : count ? 'Multiple faces' : 'No face detected',
            framing, eyes, prompt, active: !!task };
    }
    return { observe, challenge };
}

export function monitor(video) {
    const byId = id => document.getElementById(id);
    const test = byId('challenge');
    const guide = coach();
    let worker, timer, timeout, lastFrame, closed = false, lastPrompt = '', promptUntil = 0;
    const show = (id, message) => {
        if (byId(id).textContent !== message) byId(id).textContent = message;
    };
    function reset(message) {
        for (const id of ['faceCheck', 'framingCheck', 'eyeCheck']) show(id, '—');
        show('prompt', message);
        test.disabled = true;
    }
    function stop() {
        closed = true;
        clearTimeout(timer);
        clearTimeout(timeout);
        worker?.terminate();
        test.onclick = null;
        reset('');
    }
    function fail() {
        stop();
        show('prompt', 'Camera checks unavailable. Preview still works.');
    }
    function watchdog() {
        clearTimeout(timeout);
        timeout = setTimeout(() => {
            stop();
            show('prompt', 'Video stalled. Restart the camera to resume checks.');
        }, 6000);
    }
    async function sample() {
        if (closed) return;
        if (video.readyState < 2 || video.currentTime === lastFrame) {
            timer = setTimeout(sample, 125);
            return;
        }
        lastFrame = video.currentTime;
        try {
            const frame = await createImageBitmap(video, {
                resizeWidth: 480, resizeHeight: Math.round(480 * video.videoHeight / video.videoWidth)
            });
            if (closed) frame.close();
            else worker.postMessage(frame, [frame]);
        } catch {
            if (!closed) fail();
        }
    }
    reset('Starting on-device checks…');
    try {
        worker = new Worker('/vision-worker.js', { type: 'module' });
        timeout = setTimeout(fail, 30000);
        worker.onerror = fail;
        worker.onmessage = ({ data }) => {
            if (closed) return;
            watchdog();
            if (!data.ready) {
                const result = guide.observe(data, performance.now());
                show('faceCheck', result.face);
                show('framingCheck', result.framing);
                show('eyeCheck', result.eyes);
                test.disabled = result.active || data.count !== 1 || data.blink == null;
                if (result.prompt) {
                    lastPrompt = result.prompt;
                    promptUntil = performance.now() + 5000;
                } else if (performance.now() > promptUntil) lastPrompt = '';
                show('prompt', result.prompt || (result.eyes === 'Closed for 2s+' ?
                    'Eyes look closed. Take a break if needed.' : lastPrompt));
            }
            timer = setTimeout(sample, 120);
        };
        test.onclick = () => {
            lastPrompt = '';
            test.disabled = true;
            guide.challenge(crypto.getRandomValues(new Uint8Array(1))[0] % 2 ? 1 : -1, performance.now());
        };
    } catch {
        fail();
    }
    return stop;
}
