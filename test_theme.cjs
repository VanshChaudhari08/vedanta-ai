const {test} = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const source = fs.readFileSync('./static/js/theme.js', 'utf8');

function setup({saved = null, blockedStorage = false} = {}) {
    const classes = new Set();
    const store = new Map(saved ? [['vedanta-theme', saved]] : []);
    const buttons = [0, 1, 2].map(() => ({
        attributes: {}, icon: {}, setAttribute(k, v) { this.attributes[k] = v; },
        querySelector() { return this.icon; },
    }));
    const root = {dataset: {}, classList: {
        toggle(k, value) { if (value) classes.add(k); else classes.delete(k); },
        contains: k => classes.has(k),
    }};
    const listeners = [];
    const document = {documentElement: root, querySelectorAll: () => buttons,
        addEventListener(name, handler, capture) { listeners.push({name, handler, capture}); }};
    const window = {localStorage: {
        getItem(k) { if (blockedStorage) throw new Error('blocked'); return store.get(k); },
        setItem(k, v) { if (blockedStorage) throw new Error('blocked'); store.set(k, v); },
    }};
    const context = vm.createContext({window, document});
    vm.runInContext(source, context);
    function click(button = buttons[0]) {
        listeners[0].handler({target: {closest: () => button}, preventDefault() {}, stopImmediatePropagation() {}});
    }
    return {window, root, store, buttons, listeners, click, context};
}

test('one click changes the theme and all moon/sun buttons; next click restores light', () => {
    const ui = setup({saved: 'light'});
    ui.click();
    assert.equal(ui.root.dataset.bsTheme, 'dark');
    assert.equal(ui.root.classList.contains('dark-theme'), true);
    assert.equal(ui.store.get('vedanta-theme'), 'dark');
    ui.buttons.forEach(button => assert.equal(button.icon.className, 'bi bi-sun'));
    ui.click(ui.buttons[1]);
    assert.equal(ui.root.dataset.bsTheme, 'light');
    ui.buttons.forEach(button => assert.equal(button.icon.className, 'bi bi-moon-stars'));
});

test('late shared initialization does not reset the chosen theme', () => {
    const ui = setup({saved: 'light'});
    ui.click();
    ui.window.VedantaTheme.initialize();
    assert.equal(ui.root.dataset.bsTheme, 'dark');
});

test('blocked storage still allows switching and later initialization', () => {
    const ui = setup({blockedStorage: true});
    ui.click();
    ui.window.VedantaTheme.initialize();
    assert.equal(ui.root.dataset.bsTheme, 'dark');
});

test('reloading the controller never registers a second click handler', () => {
    const ui = setup();
    vm.runInContext(source, ui.context);
    assert.equal(ui.listeners.length, 1);
    assert.equal(ui.listeners[0].capture, true);
    ui.click();
    assert.equal(ui.root.dataset.bsTheme, 'dark');
});

test('a button added after initialization is handled without rebinding', () => {
    const ui = setup();
    const added = {icon: {}, attributes: {}, setAttribute(k, v) { this.attributes[k] = v; }, querySelector() { return this.icon; }};
    ui.buttons.push(added);
    ui.click(added);
    assert.equal(added.attributes['aria-pressed'], 'true');
    assert.equal(added.icon.className, 'bi bi-sun');
});
