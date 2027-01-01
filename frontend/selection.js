import { api, startPage } from './api.js';

await startPage();
const config = {
    hasFile: false,
    selectedFile: null,
    persona: 'Formal'
};

const fileInput = document.getElementById('fileInput');
const dropZone = document.getElementById('dropZone');
const status = document.getElementById('fileStatus');
const promptText = document.getElementById('promptText');

const uploadError = document.getElementById('uploadError');

const MAX_RESUME_SIZE_BYTES = 5 * 1024 * 1024;

const ALLOWED_EXTENSIONS = [
    "pdf",
    "docx"
];


// --- File Handling ---
fileInput.addEventListener('change', (e) => handleUpload(e.target.files[0]));

// ==========================================
// RESUME UPLOAD HANDLING
// ==========================================

function showUploadError(message) {
    uploadError.textContent = message;
    uploadError.style.display = 'block';
}

function clearUploadError() {
    uploadError.textContent = '';
    uploadError.style.display = 'none';
}

function handleUpload(file) {

    if (!file) return;

    clearUploadError();

    // Check file extension
    const extension = file.name
        .split('.')
        .pop()
        .toLowerCase();

    if (!ALLOWED_EXTENSIONS.includes(extension)) {

        config.hasFile = false;
        config.selectedFile = null;

        fileInput.value = '';

        promptText.style.display = 'block';
        status.textContent = '';
        status.style.display = 'none';

        dropZone.style.borderColor = '';

        showUploadError(
            "Only PDF and DOCX resume files are supported."
        );

        checkForm();
        return;
    }

    // Check empty file
    if (file.size === 0) {

        config.hasFile = false;
        config.selectedFile = null;

        fileInput.value = '';

        showUploadError(
            "The selected resume file is empty."
        );

        checkForm();
        return;
    }

    // Check maximum file size
    if (file.size > MAX_RESUME_SIZE_BYTES) {

        config.hasFile = false;
        config.selectedFile = null;

        fileInput.value = '';

        promptText.style.display = 'block';
        status.textContent = '';
        status.style.display = 'none';

        dropZone.style.borderColor = '';

        showUploadError(
            "Resume file must not exceed 5 MB."
        );

        checkForm();
        return;
    }

    // Save valid uploaded file
    setupKey = crypto.randomUUID();
    parsedSkills = null;
    config.hasFile = true;
    config.selectedFile = file;

    promptText.style.display = 'none';

    status.textContent =
        `✓ ${file.name.toUpperCase()} LOADED`;

    status.style.display = 'block';

    dropZone.style.borderColor = 'var(--success)';

    checkForm();
}

// --- Persona Handling ---
function updatePersona(type, el) {
    document.querySelectorAll('.persona-card').forEach(c => c.classList.remove('selected'));
    el.classList.add('selected');
    config.persona = type;
    setupKey = crypto.randomUUID();
}

// ==========================================
// FORM VALIDATION
// ==========================================

function checkForm() {

    const consent =
        document.getElementById('consent').checked;

    const btn =
        document.getElementById('submitBtn');

    const canStart =
        config.hasFile && consent;

    if (canStart) {

        btn.classList.add('ready');

    } else {

        btn.classList.remove('ready');

    }

    btn.disabled = !canStart;
}


// ==========================================
// BACKEND RESUME ANALYSIS
// ==========================================

let busy = false, parsedSkills;
let setupKey = crypto.randomUUID();
dropZone.addEventListener('click', event => {
    if (event.target !== fileInput && !busy) fileInput.click();
});
dropZone.tabIndex = 0;
dropZone.setAttribute('role', 'button');
dropZone.addEventListener('keydown', event => {
    if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        dropZone.click();
    }
});
for (const [id, persona] of [['formalCard', 'Formal'], ['friendlyCard', 'Friendly']]) {
    const card = document.getElementById(id);
    card.addEventListener('click', () => { if (!busy) updatePersona(persona, card); });
}
const consent = document.getElementById('consent');
consent.addEventListener('change', checkForm);
const submit = document.getElementById('submitBtn');
submit.addEventListener('click', async () => {
    if (busy || !consent.checked || !config.selectedFile) return;
    busy = submit.disabled = consent.disabled = fileInput.disabled = true;
    clearUploadError();
    const label = document.getElementById('btnLabel');
    label.textContent = 'Analyzing resume...';
    const formData = new FormData();
    formData.append('resume', config.selectedFile);
    try {
        parsedSkills ??= (await api('parse-resume', formData)).skills;
        const setup = await api('attempts', {
            skills: parsedSkills, persona: config.persona, requestId: setupKey
        });
        location.assign('/instruction.html?id=' + setup.id);
    } catch (err) {
        showUploadError(err.message);
        label.textContent = 'Retry analysis';
        busy = consent.disabled = fileInput.disabled = false;
        checkForm();
    }
});

// --- Matrix Background Script ---
function initMatrix() {
    const c = document.getElementById('bgCanvas'), ctx = c.getContext('2d');
    c.width = window.innerWidth; c.height = window.innerHeight;
    const drops = Array(Math.floor(c.width/16)).fill(1);
    setInterval(() => {
        ctx.fillStyle = "rgba(2, 6, 23, 0.15)";
        ctx.fillRect(0,0,c.width,c.height);
        ctx.fillStyle = "#1e293b";
        ctx.font = "15px monospace";
        drops.forEach((y, i) => {
            ctx.fillText(Math.random() > 0.5 ? "0" : "1", i*16, y*16);
            if(y*16 > c.height && Math.random() > 0.98) drops[i] = 0;
            drops[i]++;
        });
    }, 40);
}
initMatrix();
