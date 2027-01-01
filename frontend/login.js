import { api, startPage } from './api.js';

const mode = (await startPage(true)).mode;
const form = document.querySelector('form');
const error = document.getElementById('error-msg');
if (mode === 'oidc') {
    document.querySelectorAll('.form-group').forEach(el => el.remove());
    document.getElementById('btnText').textContent = 'Sign in with your institution';
    if (location.search) {
        error.textContent = 'Sign-in failed. Check your invitation or try again.';
        error.style.display = 'block';
    }
} else {
    document.querySelector('.eye-toggle').addEventListener('click', () => {
        const dob = document.getElementById('dob');
        dob.type = dob.type === 'password' ? 'text' : 'password';
    });
}
form.hidden = false;
form.addEventListener('submit', async event => {
    event.preventDefault();
    const button = document.getElementById('loginBtn');
    button.disabled = true;
    error.style.display = 'none';
    try {
        const credentials = mode === 'local' ? {
            enrollment: document.getElementById('enrollment').value.trim(),
            dob: document.getElementById('dob').value.trim()
        } : {};
        const data = await api('login', credentials);
        location.assign(data.redirect || '/selection.html');
    } catch (err) {
        error.textContent = err.message;
        error.style.display = 'block';
        button.disabled = false;
    }
});

// --- 2. TYPEWRITER ENGINE ---
const phrases = ["Interview Reviewer", "Sign in to start practicing."];
let pIdx = 0, cIdx = 0, isDeleting = false;
const typeEl = document.getElementById('typewriter');

function type() {
    const current = phrases[pIdx];
    typeEl.innerText = isDeleting ? current.substring(0, cIdx--) : current.substring(0, cIdx++);
    let speed = isDeleting ? 40 : 70;
    if (!isDeleting && cIdx === current.length + 1) { speed = 2000; isDeleting = true; }
    else if (isDeleting && cIdx === 0) { isDeleting = false; pIdx = (pIdx + 1) % phrases.length; speed = 500; }
    setTimeout(type, speed);
}

// --- 4. MATRIX BACKGROUND ---
const canvas = document.getElementById('codeCanvas');
const ctx = canvas.getContext('2d');
function resize() { canvas.width = window.innerWidth; canvas.height = window.innerHeight; }
window.addEventListener('resize', resize);
resize();

const chars = "01".split("");
const fontSize = 16;
const columns = canvas.width / fontSize;
const drops = Array(Math.floor(columns)).fill(1);

function draw() {
    // This creates the fading trail effect
    ctx.fillStyle = "rgba(2, 6, 23, 0.15)";
    ctx.fillRect(0, 0, canvas.width, canvas.height);

    // CHANGED: Use your primary color (#6366f1) so the numbers glow
    // previously it was "#1e293b" which was too dark
    ctx.fillStyle = "#141553";

    ctx.font = fontSize + "px 'Fira Code'";
    for (let i = 0; i < drops.length; i++) {
        const char = chars[Math.floor(Math.random() * chars.length)];
        ctx.fillText(char, i * fontSize, drops[i] * fontSize);

        // Randomly reset drops to create the rain effect
        if (drops[i] * fontSize > canvas.height && Math.random() > 0.985) drops[i] = 0;
        drops[i]++;
    }
}
setInterval(draw, 33);
type();
