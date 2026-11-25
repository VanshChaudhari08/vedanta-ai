const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function setup({reduced = false} = {}) {
  const nodes = new Map(), frames = new Map(), timers = new Map(), delays = [];
  let restored = false, sequence = 0;
  const element = id => {
    if (!nodes.has(id)) {
      const classes = new Set();
      nodes.set(id, {textContent: '', attributes: {},
        classList: {add: name => classes.add(name), remove: name => classes.delete(name),
          contains: name => classes.has(name), toggle: (name, on) => on ? classes.add(name) : classes.delete(name)},
        setAttribute(name, value) { this.attributes[name] = value; }, focus() {},
      });
    }
    return nodes.get(id);
  };
  const ctx = {setTransform() {}, clearRect() {}, fillRect() {}, beginPath() {}, arc() {}, fill() {}};
  element('scanLoaderCanvas').getContext = () => ctx;
  element('scanLoaderCanvas').getBoundingClientRect = () => ({width: 240, height: 320});
  const document = {getElementById: element, documentElement: element('html'), hidden: false,
    activeElement: {isConnected: true, focus() { restored = true; }}, addEventListener() {}};
  const window = {performance: {now: () => 0}, matchMedia: () => ({matches: reduced, addEventListener() {}}),
    addEventListener() {}, setTimeout: (callback, delay) => { delays.push(delay); timers.set(++sequence, callback); return sequence; },
    clearTimeout: id => timers.delete(id),
    requestAnimationFrame: callback => {frames.set(++sequence, callback); return sequence;},
    cancelAnimationFrame: id => frames.delete(id),
  };
  vm.runInNewContext(fs.readFileSync('static/js/scan-loader.js', 'utf8'), {window, document, TextDecoder});
  const tick = () => { const pending = [...timers.values()]; timers.clear(); pending.forEach(callback => callback()); };
  const drain = () => { let count = 0; while (timers.size && count++ < 200) tick(); };
  return {loader: window.VedantaScanProgress, element, frames, timers, delays, tick, drain,
    async flush() { for (let i = 0; i < 3; i++) { drain(); await Promise.resolve(); } }, restored: () => restored};
}
function response(events, split = false) {
  const bytes = new TextEncoder().encode(events.map(event => JSON.stringify(event)).join('\n') + '\n');
  const chunks = split ? Array.from(bytes, byte => Uint8Array.of(byte)) : [bytes];
  let offset = 0;
  return {headers: {get: () => 'application/x-ndjson'}, body: {getReader: () => ({
    read: async () => offset < chunks.length ? {value: chunks[offset++], done: false} : {done: true},
    cancel: async () => {}, releaseLock() {},
  })}};
}

test('elapsed animation time never invents processing progress', () => {
  const state = setup(); state.loader.start();
  assert.equal(state.element('scanLoaderPercent').textContent, '0%');
  const callbacks = [...state.frames.values()]; state.frames.clear();
  callbacks.forEach(callback => callback(300000));
  assert.equal(state.element('scanLoaderPercent').textContent, '0%');
  state.loader.fail();
  assert.equal(state.frames.size, 0);
});

test('counter maintains the same speed despite server jumps and waits at 99 for completion', async () => {
  const state = setup(); state.loader.start();
  await state.loader.readResponse(response([{type: 'progress', percent: 40}, {type: 'result', success: true}]));
  assert.equal(state.element('scanLoaderPercent').textContent, '0%');
  for (let value = 1; value <= 10; value++) {
    state.tick();
    assert.equal(state.element('scanLoaderPercent').textContent, value + '%');
  }
  state.drain();
  assert.equal(state.element('scanLoaderPercent').textContent, '99%');
  assert.equal(state.timers.size, 0);
  assert.ok(state.delays.every(delay => delay === 140));
  const done = state.loader.complete();
  assert.equal(state.element('scanLoaderPercent').textContent, '99%');
  assert.equal(state.element('scanProgress').classList.contains('d-none'), false);
  await state.flush(); await done;
  assert.equal(state.element('scanLoaderPercent').textContent, '100%');
});

test('failure cancels pending counter updates', async () => {
  const state = setup(); state.loader.start();
  await state.loader.readResponse(response([{type: 'progress', percent: 80}, {type: 'result', success: true}]));
  assert.equal(state.element('scanLoaderPercent').textContent, '0%');
  state.loader.fail(); state.drain();
  assert.equal(state.element('scanLoaderPercent').textContent, '0%');
  assert.equal(state.timers.size, 0);
});

test('server progress survives fragmented UTF-8 and completion is shown before closing', async () => {
  const state = setup(); state.loader.start();
  const result = await state.loader.readResponse(response([
    {type: 'progress', percent: 40, message: 'पत्ती का विश्लेषण'},
    {type: 'result', success: true, private_scan: true, html: '<p>Result</p>'},
  ], true));
  assert.equal(state.element('scanLoaderMessage').textContent, 'पत्ती का विश्लेषण');
  state.drain();
  assert.equal(state.element('scanLoaderPercent').textContent, '99%');
  assert.equal(result.private_scan, true);
  const completion = state.loader.complete();
  await state.flush(); await completion;
  assert.equal(state.element('scanLoaderPercent').attributes['aria-valuenow'], '100');
  assert.equal(state.element('scanProgress').classList.contains('d-none'), true);
  assert.equal(state.restored(), true);
});

test('progress cannot move backwards and resets for the next scan', async () => {
  const state = setup(); state.loader.start();
  await state.loader.readResponse(response([
    {type: 'progress', percent: 60}, {type: 'progress', percent: 20}, {type: 'result', success: true},
  ]));
  state.drain();
  assert.equal(state.element('scanLoaderPercent').textContent, '99%');
  state.loader.fail(); state.loader.start();
  assert.equal(state.element('scanLoaderPercent').textContent, '0%');
  state.loader.fail();
});

test('a server failure never becomes a successful 100 percent result', async () => {
  const state = setup(); state.loader.start();
  await assert.rejects(state.loader.readResponse(response([
    {type: 'progress', percent: 40}, {type: 'error', error: 'Please try again.'},
  ])), error => error.publicMessage === 'Please try again.');
  state.drain();
  assert.equal(state.element('scanLoaderPercent').textContent, '99%');
  state.loader.fail();
  assert.equal(state.element('html').classList.contains('scan-in-progress'), false);
});

test('an interrupted stream without a final result is rejected', async () => {
  const state = setup(); state.loader.start();
  await assert.rejects(state.loader.readResponse(response([{type: 'progress', percent: 80}])), /Scan result missing/);
  state.drain();
  assert.equal(state.element('scanLoaderPercent').textContent, '99%');
  state.loader.fail();
});

test('reduced motion renders a static grid without an animation loop', async () => {
  const state = setup({reduced: true}); state.loader.start();
  assert.equal(state.frames.size, 0);
  await state.loader.readResponse(response([{type: 'progress', percent: 20}, {type: 'result', success: true}]));
  state.tick();
  assert.equal(state.element('scanLoaderPercent').textContent, '1%');
  assert.equal(state.frames.size, 0);
  state.loader.fail();
});

test('standard JSON validation errors remain available to the upload handler', async () => {
  const state = setup();
  const result = await state.loader.readResponse({headers: {get: () => 'application/json'}, json: async () => ({success: false, error: 'Invalid image'})});
  assert.equal(result.error, 'Invalid image');
});

test('a result received while waiting at 99 completes and closes the loader', async () => {
  const state = setup(); state.loader.start(); state.drain();
  assert.equal(state.element('scanLoaderPercent').textContent, '99%');
  assert.match(state.element('scanLoaderMessage').textContent, /Still processing/);
  const result = await state.loader.readResponse({headers: {get: () => 'application/json'},
    json: async () => ({success: true, private_scan: true, html: '<p>Private result</p>'})});
  assert.equal(result.private_scan, true);
  const done = state.loader.complete();
  await state.flush(); await done;
  assert.equal(state.element('scanLoaderPercent').textContent, '100%');
  assert.equal(state.element('scanProgress').classList.contains('d-none'), true);
});

test('a terminal result returns even when stream shutdown never completes', async () => {
  const state = setup();
  let reads = 0, cancelled = false;
  const result = await state.loader.readResponse({headers: {get: () => 'application/x-ndjson'}, body: {
    getReader: () => ({
      async read() {
        reads++;
        if (reads > 1) throw new Error('Must not wait for EOF');
        return {done: false, value: new TextEncoder().encode('{"type":"result","success":true,"redirect_url":"/user/result/?session_id=9"}\n')};
      },
      cancel() { cancelled = true; return new Promise(() => {}); },
      releaseLock() {},
    }),
  }});
  assert.equal(result.success, true);
  assert.equal(reads, 1);
  assert.equal(cancelled, true);
});
