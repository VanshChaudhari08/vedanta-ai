const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const source = fs.readFileSync('static/js/home-leaf-stack.js', 'utf8');

class Element {
  constructor() {
    this.events = {}; this.dataset = {}; this.attributes = {}; this.style = {}; this.classes = new Set();
    this.classList = {add: (...names) => names.forEach(name => this.classes.add(name)), remove: (...names) => names.forEach(name => this.classes.delete(name)), toggle: (name, value) => value ? this.classes.add(name) : this.classes.delete(name)};
  }
  addEventListener(name, callback) { (this.events[name] ||= []).push(callback); }
  emit(name, event = {}) { (this.events[name] || []).forEach(callback => callback(event)); }
  setAttribute(name, value) { this.attributes[name] = value; }
}
function setup({total = 8, reduced = false} = {}) {
  const root = new Element(), stage = new Element(), label = new Element(), count = new Element(), icon = new Element();
  const previous = new Element(), next = new Element(), pause = new Element();
  pause.dataset = {playLabel: 'Play slideshow', pauseLabel: 'Pause slideshow'};
  const cards = Array.from({length: total}, (_, i) => { const card = new Element(); card.dataset.label = `Plant ${i + 1}`; return card; });
  const elements = {'[data-stack-stage]': stage, '[data-stack-label]': label, '[data-stack-count]': count, '[data-stack-pause-icon]': icon,
    '[data-stack-action="previous"]': previous, '[data-stack-action="next"]': next, '[data-stack-action="pause"]': pause};
  root.querySelector = selector => elements[selector];
  root.querySelectorAll = selector => selector === '[data-stack-card]' ? cards : [previous, pause, next];
  root.contains = target => target === stage || Object.values(elements).includes(target);
  const captures = new Set();
  stage.setPointerCapture = id => captures.add(id);
  stage.hasPointerCapture = id => captures.has(id);
  stage.releasePointerCapture = id => captures.delete(id);
  stage.getBoundingClientRect = () => ({width: 361.12});
  const document = new Element(); document.readyState = 'complete'; document.hidden = false;
  document.querySelectorAll = () => [root];
  const window = new Element(), motion = new Element(); motion.matches = reduced; window.matchMedia = () => motion;
  let id = 0; const intervals = new Map(), frames = new Map(), transitions = [];
  vm.runInNewContext(source, {document, window,
    setInterval: callback => { intervals.set(++id, callback); return id; }, clearInterval: key => intervals.delete(key),
    setTimeout: callback => transitions.push(callback),
    requestAnimationFrame: callback => { frames.set(++id, callback); return id; }, cancelAnimationFrame: key => frames.delete(key)});
  return {root, stage, label, count, icon, cards, previous, next, pause, document, window, motion, intervals, frames, captures,
    active: () => cards.findIndex(card => card.dataset.pos === '0'),
    complete: () => { while (transitions.length) transitions.shift()(); },
    tick: () => { for (const callback of [...intervals.values()]) callback(); },
    paint: () => { const pending = [...frames.values()]; frames.clear(); pending.forEach(callback => callback()); },
    pointer: (name, x, y = 0) => stage.emit(name, {pointerId: 1, clientX: x, clientY: y, isPrimary: true, button: 0})};
}

test('all eight images cycle and every card beyond depth two stays hidden', () => {
  const state = setup();
  assert.equal(state.cards.filter(card => card.dataset.pos === '3').length, 5);
  for (let i = 1; i <= 8; i++) {
    state.tick(); assert.equal(state.active(), i % 8); state.complete();
    assert.equal(state.cards.filter(card => card.attributes['aria-hidden'] === 'false').length, 1);
  }
  assert.equal(state.count.textContent, '1 / 8');
});
test('autoplay keeps the supplied alternating left and right exits', () => {
  const state = setup(); state.tick(); assert.ok(state.cards[0].classes.has('leaf-stack-exit-left'));
  state.complete(); state.tick(); assert.ok(state.cards[1].classes.has('leaf-stack-exit-right'));
});
test('buttons and keyboard navigation work in both directions', () => {
  const state = setup(); state.next.emit('click'); assert.equal(state.active(), 1); state.complete();
  state.previous.emit('click'); assert.equal(state.active(), 0); state.complete();
  let prevented = false; state.stage.emit('keydown', {key: 'ArrowLeft', preventDefault() {prevented = true;}});
  assert.equal(state.active(), 7); assert.ok(prevented); assert.equal(state.label.textContent, 'Plant 8');
});
test('horizontal dragging tracks a single animation frame and swipes to the next card', () => {
  const state = setup(); state.pointer('pointerdown', 200); state.pointer('pointermove', 100); state.pointer('pointermove', 80);
  assert.equal(state.frames.size, 1); state.paint(); assert.match(state.cards[0].style.transform, /-120px/);
  state.pointer('pointerup', 80); assert.equal(state.active(), 1); assert.equal(state.captures.size, 0);
});
test('swiping right selects the previous image and cancelled gestures never flip', () => {
  const state = setup(); state.pointer('pointerdown', 0); state.pointer('pointermove', 100); state.pointer('pointercancel', 100);
  assert.equal(state.active(), 0); assert.equal(state.cards[0].style.transform, '');
  state.pointer('pointerdown', 0); state.pointer('pointermove', 100); state.pointer('pointerup', 100);
  assert.equal(state.active(), 7);
});

test('right swipes remove the outgoing image instead of adding it to the visible stack', () => {
  const state = setup();
  for (const expected of [7, 6, 5]) {
    const outgoing = state.cards[state.active()];
    state.pointer('pointerdown', 0);
    state.pointer('pointermove', 120);
    state.paint();
    state.pointer('pointerup', 120);
    state.complete();
    assert.equal(state.active(), expected);
    assert.equal(outgoing.dataset.pos, '3');
    assert.equal(state.cards.filter(card => card.dataset.pos !== '3').length, 3);
    assert.equal(state.cards[(expected + 7) % 8].dataset.pos, '1');
  }
  state.pointer('pointerdown', 200);
  state.pointer('pointermove', 80);
  state.paint();
  state.pointer('pointerup', 80);
  state.complete();
  assert.equal(state.active(), 6);
  assert.equal(state.cards[5].dataset.pos, '3');
});
test('vertical touch scrolling is not treated as a card swipe', () => {
  const state = setup(); state.pointer('pointerdown', 100); state.pointer('pointermove', 110, 100); state.pointer('pointerup', 110, 100);
  assert.equal(state.active(), 0); assert.equal(state.captures.size, 0); assert.equal(state.intervals.size, 1);
});
test('pause persists across hover and focus changes', () => {
  const state = setup(); state.pause.emit('click'); assert.equal(state.intervals.size, 0);
  state.root.emit('mouseenter'); state.root.emit('mouseleave'); state.root.emit('focusin'); state.root.emit('focusout', {relatedTarget: null});
  assert.equal(state.intervals.size, 0); assert.equal(state.pause.attributes['aria-label'], 'Play slideshow');
  state.pause.emit('click'); assert.equal(state.intervals.size, 1);
});
test('hover, hidden pages and page teardown suspend the timer', () => {
  const state = setup(); state.root.emit('mouseenter'); assert.equal(state.intervals.size, 0);
  state.root.emit('mouseleave'); assert.equal(state.intervals.size, 1);
  state.document.hidden = true; state.document.emit('visibilitychange'); assert.equal(state.intervals.size, 0);
  state.document.hidden = false; state.document.emit('visibilitychange'); assert.equal(state.intervals.size, 1);
  state.window.emit('pagehide'); assert.equal(state.intervals.size, 0); state.window.emit('pageshow'); assert.equal(state.intervals.size, 1);
});
test('reduced motion starts paused and a single image never starts a timer', () => {
  const reduced = setup({reduced: true}); assert.equal(reduced.intervals.size, 0); assert.equal(reduced.pause.attributes['aria-pressed'], 'true');
  const single = setup({total: 1}); assert.equal(single.intervals.size, 0); assert.equal(single.next.disabled, true);
});
