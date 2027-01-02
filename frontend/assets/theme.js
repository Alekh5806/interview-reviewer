// Run before CSS so the first paint uses the selected palette.
(() => {
    const root = document.documentElement;
    const dark = matchMedia('(prefers-color-scheme: dark)');
    let choice = 'dark';
    try {
        const saved = localStorage.getItem('reviewer_theme');
        if (['light', 'dark', 'system'].includes(saved)) choice = saved;
    } catch { /* Preferences are optional. */ }

    function apply() {
        root.dataset.theme = choice === 'system' ? (dark.matches ? 'dark' : 'light') : choice;
        document.querySelectorAll('#themes button').forEach(button =>
            button.setAttribute('aria-pressed', String(button.dataset.theme === choice)));
    }
    apply();
    dark.addEventListener?.('change', apply);
    document.addEventListener('DOMContentLoaded', () => {
        apply();
        const menu = document.getElementById('menu');
        const appearance = document.getElementById('appearance');
        const themes = document.getElementById('themes');
        let open;
        function close(restore = false) {
            if (!open) return;
            open.setAttribute('aria-expanded', 'false');
            themes.hidden = true;
            if (restore) open.focus();
            open = null;
        }

        for (const trigger of [menu, appearance].filter(Boolean)) {
            trigger.addEventListener('click', () => {
                const wasOpen = open === trigger;
                close();
                if (wasOpen) return;
                open = trigger;
                trigger.setAttribute('aria-expanded', 'true');
                if (trigger === appearance) themes.hidden = false;
            });
        }
        themes.addEventListener('click', event => {
            const button = event.target.closest('button');
            if (!button) return;
            choice = button.dataset.theme;
            try { localStorage.setItem('reviewer_theme', choice); } catch { /* In memory only. */ }
            apply();
            close(true);
        });
        document.addEventListener('keydown', event => {
            if (event.key === 'Escape') close(true);
        });
        for (const type of ['click', 'focusin']) {
            document.addEventListener(type, event => {
                if (!open || open.contains(event.target)) return;
                const panel = document.getElementById(open.getAttribute('aria-controls'));
                if (!panel.contains(event.target)) close();
            });
        }
    });
})();
