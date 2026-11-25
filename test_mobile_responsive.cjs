const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function fixture(width, withControls = false) {
    const handlers = new Map();
    const screen = {matches: width < 1024, addEventListener(name, fn) { this.change = fn; }};
    const properties = new Map();
    const classList = () => {
        const values = new Set();
        return {contains: k => values.has(k), remove: k => values.delete(k),
            toggle(k, force) { const on = force === undefined ? !values.has(k) : force; if (on) values.add(k); else values.delete(k); return on; }};
    };
    const attrs = () => {
        const values = new Map();
        return {hasAttribute: k => values.has(k), getAttribute: k => values.get(k) ?? null,
            setAttribute: (k, v) => values.set(k, v), removeAttribute: k => values.delete(k)};
    };
    const table = attrs();
    const trigger = attrs();
    trigger.setAttribute('aria-controls', 'mobileSidebar');
    let shown = false, hides = 0;
    const menu = {id: 'mobileSidebar', classList: {contains: () => shown}};
    const theme = Object.assign(attrs(), {icon: {className: 'bi bi-moon-stars'}, handlers: {},
        addEventListener(name, fn) { this.handlers[name] = fn; },
        querySelector() { return this.icon; }});
    const profileTrigger = Object.assign(attrs(), {handlers: {}, addEventListener(name, fn) { this.handlers[name] = fn; }, focus() {}});
    const profile = {classList: classList(), handlers: {}, contains: node => node === profileTrigger,
        querySelector: () => profileTrigger, addEventListener(name, fn) { this.handlers[name] = fn; }};
    const rootClasses = classList();
    const document = {
        documentElement: {classList: rootClasses, dataset: {}, style: {setProperty: (k, v) => properties.set(k, v), removeProperty: k => properties.delete(k)}},
        addEventListener(name, fn) { const old = handlers.get(name); handlers.set(name, event => { old?.(event); fn(event); }); },
        querySelectorAll(selector) {
            if (withControls && selector === '[data-theme-toggle]') return [theme];
            if (withControls && selector === '.profile-hover') return [profile];
            if (selector === '.table-responsive') return [table];
            if (selector === '.offcanvas') return [menu];
            if (selector === '.offcanvas.show') return shown ? [menu] : [];
            if (selector === '[data-bs-toggle="offcanvas"]') return [trigger];
            return [];
        },
    };
    const window = {
        matchMedia: () => screen, innerHeight: 800, addEventListener() {},
        visualViewport: {height: 600, addEventListener() {}},
        bootstrap: {Offcanvas: {getInstance: () => ({hide() { hides++; shown = false; }})}},
    };
    const saved = new Map();
    vm.runInNewContext(fs.readFileSync('./static/js/mobile-responsive.js', 'utf8'), {document, window, Map,
        localStorage: {getItem: k => saved.get(k), setItem: (k, v) => saved.set(k, v)}});
    handlers.get('DOMContentLoaded')();
    return {table, trigger, properties, handlers, screen, theme, profile, profileTrigger, rootClasses, saved, hides: () => hides,
        show() { shown = true; handlers.get('shown.bs.offcanvas')?.({target: menu}); },
        clickLink() { handlers.get('click')?.({target: {closest: () => ({closest: () => menu})}}); },
        resize(nextWidth) { screen.matches = nextWidth < 1024; screen.change(); }};
}

for (const width of [1024, 1280, 1440, 1920]) {
    test(`desktop ${width}px: enhancement does not modify markup or viewport properties`, () => {
        const ui = fixture(width);
        assert.equal(ui.table.hasAttribute('tabindex'), false);
        assert.equal(ui.trigger.hasAttribute('aria-expanded'), false);
        assert.equal(ui.properties.size, 0);
        assert.equal(ui.handlers.has('click'), false);
    });
}

for (const width of [320, 360, 375, 390, 414, 430, 768, 820]) {
    test(`mobile/tablet ${width}px: menu, keyboard region and viewport sizing are enabled`, () => {
        const ui = fixture(width);
        assert.equal(ui.table.getAttribute('tabindex'), '0');
        assert.equal(ui.table.getAttribute('aria-label'), 'Scrollable data table');
        assert.equal(ui.properties.get('--mobile-viewport-height'), '600px');
        ui.show();
        assert.equal(ui.trigger.getAttribute('aria-expanded'), 'true');
        ui.clickLink();
        assert.equal(ui.hides(), 1);
    });
}

test('rotation to protected width restores added attributes and releases backdrop', () => {
    const ui = fixture(390);
    ui.show();
    ui.resize(1280);
    assert.equal(ui.table.hasAttribute('tabindex'), false);
    assert.equal(ui.trigger.hasAttribute('aria-expanded'), false);
    assert.equal(ui.properties.size, 0);
    assert.equal(ui.hides(), 1);
    ui.resize(820);
    assert.equal(ui.table.getAttribute('tabindex'), '0');
    assert.equal(ui.trigger.getAttribute('aria-expanded'), 'false');
});

test('mobile profile menu opens on tap and closes on outside click and Escape', () => {
    const ui = fixture(390, true);
    const event = {stopImmediatePropagation() {}};
    ui.profileTrigger.handlers.click(event);
    assert.equal(ui.profile.classList.contains('is-open'), true);
    ui.handlers.get('click')({target: {closest: () => null}});
    assert.equal(ui.profile.classList.contains('is-open'), false);
    ui.profileTrigger.handlers.click(event);
    ui.profile.handlers.keydown({key: 'Escape', stopImmediatePropagation() {}});
    assert.equal(ui.profile.classList.contains('is-open'), false);
    assert.equal(ui.profileTrigger.getAttribute('aria-expanded'), 'false');
});
