// The server owns identity. Tab storage holds only disposable interview UI state.
let csrfToken;
const keys = ['candidate_skills', 'session_persona', 'active_questions', 'active_index',
    'candidate_id', 'isLoggedIn', 'enrollment'];

function resetTab() {
    keys.forEach(key => sessionStorage.removeItem(key));
}

function leave() {
    resetTab();
    location.replace('/login.html');
}

export async function api(path, payload) {
    const options = { credentials: 'same-origin', cache: 'no-store', headers: {} };
    if (payload !== undefined) {
        options.method = 'POST';
        options.headers['X-CSRF-Token'] = csrfToken;
        if (payload instanceof FormData) {
            options.body = payload;
        } else {
            options.headers['Content-Type'] = 'application/json';
            options.body = JSON.stringify(payload);
        }
    }
    const response = await fetch('/api/' + path, options);
    if (response.status === 401 && path !== 'login') leave();
    if (!response.headers.get('Content-Type')?.includes('application/json')) {
        throw new Error('Unexpected server response. Please retry.');
    }
    const result = await response.json();
    if (!response.ok || !result.success) {
        if (result.code === 'csrf_failed') leave();
        throw new Error(result.message || 'Request failed. Please retry.');
    }
    return result.data;
}

export async function startPage(login = false) {
    let state;
    try {
        state = await api('session');
    } catch (error) {
        const message = document.createElement('p');
        message.textContent = 'Session unavailable. Reload to retry.';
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
    logout.textContent = 'Sign out';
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
    document.body.append(logout);
    window.addEventListener('storage', event => {
        if (event.key === 'reviewer_logout') leave();
    });
    window.addEventListener('pageshow', event => {
        if (event.persisted) location.reload();
    });
    return state;
}
