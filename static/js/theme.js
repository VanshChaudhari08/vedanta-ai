(function (window, document) {
    'use strict';
    if (window.VedantaTheme) return;
    const root = document.documentElement;

    function apply(dark) {
        root.classList.toggle('dark-theme', dark);
        root.dataset.bsTheme = dark ? 'dark' : 'light';
        document.querySelectorAll('[data-theme-toggle]').forEach(button => {
            button.setAttribute('aria-pressed', String(dark));
            button.setAttribute('title', dark ? 'Switch to light theme' : 'Switch to dark theme');
            const icon = button.querySelector('i');
            if (icon) icon.className = dark ? 'bi bi-sun' : 'bi bi-moon-stars';
        });
    }

    function initialize() {
        let saved = null;
        try { saved = window.localStorage.getItem('vedanta-theme'); } catch (_) {}
        apply(saved === 'dark' || (saved !== 'light' && root.classList.contains('dark-theme')));
    }

    window.VedantaTheme = {initialize};
    document.addEventListener('click', event => {
        const button = event.target.closest?.('[data-theme-toggle]');
        if (!button || button.disabled) return;
        event.preventDefault();
        // One delegated owner, including buttons inside menus and dialogs.
        event.stopImmediatePropagation();
        const dark = !root.classList.contains('dark-theme');
        apply(dark);
        try { window.localStorage.setItem('vedanta-theme', dark ? 'dark' : 'light'); } catch (_) {}
    }, true);
    initialize();
})(window, document);
