import { attemptId, startPage } from './api.js';

await startPage();
const id = attemptId();
document.querySelector('.btn-begin').addEventListener('click', start);
// --- TYPEWRITER ENGINE ---
const phrases = [
    "Review session directives.",
    "Initialize audio-visual hardware.",
    "Prepare for high-pressure simulation.",
    "Neural interface ready for input."
];
let pIdx = 0, cIdx = 0, isDel = false;
const twEl = document.getElementById('typewriter');

function type() {
    const curr = phrases[pIdx];
    twEl.innerText = isDel ? curr.substring(0, cIdx--) : curr.substring(0, cIdx++);
    let speed = isDel ? 40 : 70;
    if (!isDel && cIdx === curr.length + 1) { speed = 2000; isDel = true; }
    else if (isDel && cIdx === 0) { isDel = false; pIdx = (pIdx + 1) % phrases.length; speed = 500; }
    setTimeout(type, speed);
}

function start() {
    location.assign('/interview.html?id=' + id);
}

// --- MATRIX ENGINE ---
const canvas = document.getElementById('codeCanvas');
const ctx = canvas.getContext('2d');
function resize() { canvas.width = window.innerWidth; canvas.height = window.innerHeight; }
window.addEventListener('resize', resize);
resize();

const chars = "01".split("");
const drops = Array(Math.floor(canvas.width / 16)).fill(1);

function draw() {
    ctx.fillStyle = "rgba(7, 11, 20, 0.15)";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = "#334155";
    ctx.font = "16px 'Fira Code'";
    for (let i = 0; i < drops.length; i++) {
        ctx.fillText(chars[Math.floor(Math.random() * chars.length)], i * 16, drops[i] * 16);
        if (drops[i] * 16 > canvas.height && Math.random() > 0.985) drops[i] = 0;
        drops[i]++;
    }
}
setInterval(draw, 33);
type();
