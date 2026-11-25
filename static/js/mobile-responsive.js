(function () {
    'use strict';
    const smallScreen = window.matchMedia('(max-width: 1023.98px)');
    let started = false;
    const addedAttributes = new Map();
    const menuExpandedValues = new Map();
    const boundProfiles = new WeakSet();

    function mobileControls() {
        document.querySelectorAll('.profile-hover').forEach(profile => {
            if (boundProfiles.has(profile)) return;
            const trigger = profile.querySelector('.profile-hover-trigger');
            if (!trigger) return;
            boundProfiles.add(profile);
            trigger.addEventListener('click', event => {
                if (!smallScreen.matches) return;
                event.stopImmediatePropagation();
                const expanded = profile.classList.toggle('is-open');
                trigger.setAttribute('aria-expanded', String(expanded));
            }, true);
            document.addEventListener('click', event => {
                if (smallScreen.matches && !profile.contains(event.target)) {
                    profile.classList.remove('is-open');
                    trigger.setAttribute('aria-expanded', 'false');
                }
            });
            profile.addEventListener('keydown', event => {
                if (smallScreen.matches && event.key === 'Escape') {
                    event.stopImmediatePropagation();
                    profile.classList.remove('is-open');
                    trigger.setAttribute('aria-expanded', 'false');
                    trigger.focus();
                }
            });
        });
    }

    function addAttribute(element, name, value) {
        if (element.hasAttribute(name)) return;
        if (!addedAttributes.has(element)) addedAttributes.set(element, []);
        addedAttributes.get(element).push(name);
        element.setAttribute(name, value);
    }

    function updateMenuState(menu, expanded) {
        if (!smallScreen.matches || !menu?.id) return;
        document.querySelectorAll('[data-bs-toggle="offcanvas"]').forEach(trigger => {
            if (trigger.getAttribute('aria-controls') === menu.id) {
                if (!menuExpandedValues.has(trigger)) menuExpandedValues.set(trigger, trigger.getAttribute('aria-expanded'));
                addAttribute(trigger, 'aria-expanded', 'false');
                trigger.setAttribute('aria-expanded', String(expanded));
            }
        });
    }

    function updateViewportHeight() {
        if (!smallScreen.matches) {
            document.documentElement.style.removeProperty('--mobile-viewport-height');
            return;
        }
        document.documentElement.style.setProperty('--mobile-viewport-height',
            (window.visualViewport?.height || window.innerHeight) + 'px');
    }

    function initialize() {
        if (!smallScreen.matches) return;
        mobileControls();
        updateViewportHeight();
        document.querySelectorAll('.table-responsive').forEach(region => {
            addAttribute(region, 'tabindex', '0');
            addAttribute(region, 'role', 'region');
            addAttribute(region, 'aria-label', 'Scrollable data table');
        });
        document.querySelectorAll('.offcanvas').forEach(menu => updateMenuState(menu, menu.classList.contains('show')));
        if (started) return;
        started = true;
        // Bootstrap retains its existing focus trap, Escape handling and scroll lock.
        document.addEventListener('click', event => {
            if (!smallScreen.matches) return;
            const link = event.target.closest('.offcanvas a[href]');
            if (!link) return;
            const menu = link.closest('.offcanvas');
            if (menu?.classList.contains('show')) {
                window.bootstrap?.Offcanvas.getInstance(menu)?.hide();
            }
        });
        document.addEventListener('shown.bs.offcanvas', event => updateMenuState(event.target, true));
        document.addEventListener('hidden.bs.offcanvas', event => updateMenuState(event.target, false));
    }

    function onScreenChange() {
        if (smallScreen.matches) initialize();
        else {
            updateViewportHeight();
            addedAttributes.forEach((attributes, element) => attributes.forEach(name => element.removeAttribute(name)));
            addedAttributes.clear();
            menuExpandedValues.forEach((value, trigger) => {
                if (value === null) trigger.removeAttribute('aria-expanded');
                else trigger.setAttribute('aria-expanded', value);
            });
            menuExpandedValues.clear();
            // Release an open mobile backdrop when rotating to a protected width.
            if (started) document.querySelectorAll('.offcanvas.show').forEach(menu => {
                window.bootstrap?.Offcanvas.getInstance(menu)?.hide();
            });
        }
    }
    document.addEventListener('DOMContentLoaded', initialize);
    // This script is placed after page content, before third-party vendor scripts.
    // Mobile controls must remain usable even while those scripts are loading.
    initialize();
    smallScreen.addEventListener('change', onScreenChange);
    window.visualViewport?.addEventListener('resize', updateViewportHeight);
    window.addEventListener('resize', updateViewportHeight, {passive: true});
})();
