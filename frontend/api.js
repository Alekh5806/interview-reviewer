import { action } from './ui.js';

// The server owns identity. Tab storage holds only disposable interview UI state.
let csrfToken;
const keys = ['candidate_skills', 'session_persona', 'active_questions', 'active_index',
    'candidate_id', 'isLoggedIn', 'enrollment', 'reviewer_auto_read'];

function resetTab() {
    keys.forEach(key => sessionStorage.removeItem(key));
}

function leave() {
    resetTab();
    location.replace('/login.html');
}

// Only XHR exposes the point at which a file has finished uploading.
function sendFile(path, options, signal, onUploaded) {
    return new Promise((resolve, reject) => {
        const xhr = new XMLHttpRequest();
        xhr.open(options.method, '/api/' + path);
        xhr.setRequestHeader('X-CSRF-Token', options.headers['X-CSRF-Token']);
        xhr.upload.onload = onUploaded;
        xhr.onload = () => {
            if (xhr.status < 200 || xhr.status > 599) return reject(new Error('Invalid response'));
            const content = [204, 205, 304].includes(xhr.status) ? null : xhr.responseText;
            resolve(new Response(content, {
                status: xhr.status, headers: { 'Content-Type': xhr.getResponseHeader('Content-Type') || '' }
            }));
        };
        xhr.onerror = () => reject(new Error('Network failure'));
        xhr.onabort = () => reject(new DOMException('Timed out', 'AbortError'));
        signal.addEventListener('abort', () => xhr.abort(), { once: true });
        xhr.send(options.body);
    });
}

export async function api(path, payload, method = 'POST', onUploaded) {
    const options = { credentials: 'same-origin', cache: 'no-store', headers: {} };
    if (payload !== undefined) {
        options.method = method;
        options.headers['X-CSRF-Token'] = csrfToken;
        if (payload instanceof FormData) {
            options.body = payload;
        } else {
            options.headers['Content-Type'] = 'application/json';
            options.body = JSON.stringify(payload);
        }
    }
    const controller = new AbortController();
    const timeout = path.endsWith('/start') || path.endsWith('/grade') || path === 'parse-resume' || path === 'attempts' ? 50000 : 15000;
    const timer = setTimeout(() => controller.abort(), timeout);
    let response;
    try {
        response = onUploaded && payload instanceof FormData && typeof XMLHttpRequest !== 'undefined'
            ? await sendFile(path, options, controller.signal, onUploaded)
            : await fetch('/api/' + path, { ...options, signal: controller.signal });
    } catch (error) {
        throw new Error(error.name === 'AbortError' ? 'Request timed out. Please retry.' :
            'Connection lost. Check your network and retry.');
    } finally {
        clearTimeout(timer);
    }
    if (response.status === 401 && path !== 'login') leave();
    if (!response.headers.get('Content-Type')?.includes('application/json')) {
        throw new Error('Unexpected server response. Please retry.');
    }
    const result = await response.json().catch(() => null);
    if (!result) throw new Error('The server returned an unreadable response. Please retry.');
    if (!response.ok || !result.success) {
        if (result.code === 'csrf_failed') leave();
        const error = new Error(result.message || 'Request failed. Please retry.');
        error.status = response.status;
        error.code = result.code;
        throw error;
    }
    return result.data;
}

export function attemptId() {
    const id = new URLSearchParams(location.search).get('id');
    if (!/^[a-f0-9]{32}$/.test(id || '')) {
        location.replace('/history.html');
        throw new Error('Choose an interview from history.');
    }
    return id;
}

export async function startPage(login = false) {
    let state;
    try {
        state = await api('session');
    } catch (error) {
        const message = document.createElement('p');
        message.className = 'error';
        message.setAttribute('role', 'alert');
        message.textContent = 'Session unavailable. Reload the page to retry.';
        document.body.replaceChildren(message);
        throw error;
    }
    csrfToken = state.csrfToken;
    if (login) {
        resetTab();
        return state;
    }
    if (!state.authenticated) {
        leave();
        throw new Error('Sign-in required.');
    }
    const previous = sessionStorage.getItem('candidate_id');
    if (previous !== state.candidateId) {
        resetTab();
        sessionStorage.setItem('candidate_id', state.candidateId);
        if (previous) {
            location.replace('/selection.html');
            throw new Error('Account changed.');
        }
    }
    const logout = document.createElement('button');
    logout.type = 'button';
    action(logout, 'Sign out', 'exit');
    logout.className = 'sign-out';
    logout.addEventListener('click', async () => {
        logout.disabled = true;
        try {
            await api('logout', {});
            try {
                localStorage.setItem('reviewer_logout', String(Date.now()));
            } catch {
                // Logout is already effective on the server if storage is unavailable.
            }
            leave();
        } catch {
            logout.textContent = 'Retry sign out';
            logout.disabled = false;
        }
    });
    document.getElementById('account').append(logout);
    window.addEventListener('storage', event => {
        if (event.key === 'reviewer_logout') leave();
    });
    window.addEventListener('pageshow', event => {
        if (event.persisted) location.reload();
    });
    return state;
}
