const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const {measureQuality} = require('./static/js/leaf-camera.js');

function pixels(width, value) {
  const bytes = new Uint8ClampedArray(width * width * 4);
  for (let y = 0; y < width; y++) for (let x = 0; x < width; x++) {
    const i = (y * width + x) * 4;
    bytes[i] = bytes[i + 1] = bytes[i + 2] = typeof value === 'function' ? value(x, y) : value;
    bytes[i + 3] = 255;
  }
  return bytes;
}

test('quality checks distinguish exposure and low edge detail', () => {
  assert.equal(measureQuality(pixels(64, 15), 64, 64).lighting, 'dark');
  assert.equal(measureQuality(pixels(64, 250), 64, 64).lighting, 'bright');
  assert.equal(measureQuality(pixels(64, 120), 64, 64).possiblyBlurred, true);
  const detailed = measureQuality(pixels(64, (x, y) => ((x >> 2) + (y >> 2)) % 2 ? 190 : 70), 64, 64);
  assert.equal(detailed.lighting, 'ok');
  assert.equal(detailed.possiblyBlurred, false);
});

function setup({getUserMedia, secure = true, fetch, mobile = false, blobPreviewFails = false, maxUploadMB = 10} = {}) {
  const elements = new Map();
  function element(id) {
    if (elements.has(id)) return elements.get(id);
    const handlers = new Map();
    const classes = new Set();
    const node = {
      id, value: '', disabled: false, textContent: '', files: [], naturalWidth: 800, naturalHeight: 600,
      videoWidth: 1280, videoHeight: 960,
      classList: {add: c => classes.add(c), remove: c => classes.delete(c),
        toggle(c, on) { if (on) classes.add(c); else classes.delete(c); }, contains: c => classes.has(c)},
      addEventListener(name, fn) { handlers.set(name, fn); },
      async emit(name, props = {}) { return handlers.get(name)?.({preventDefault() {}, ...props}); },
      click() { return node.emit('click'); },
      setAttribute(name) { if (name === 'open') node.open = true; },
      removeAttribute(name) { if (name === 'open') node.open = false; },
      showModal() { node.open = true; }, close() { node.open = false; },
      requestSubmit() { return node.emit('submit'); }, play: async () => {}, focus() { node.focused = true; },
      getContext: () => ({drawImage() {}, getImageData: () => ({data: pixels(192, 120)})}),
      toBlob(callback) { callback({type: 'image/jpeg', size: 1000}); },
    };
    Object.defineProperty(node, 'src', {set(value) {
      node._src = value;
      if (blobPreviewFails && value.startsWith('blob:')) node.onerror?.();
      else node.onload?.();
    }, get() { return node._src; }});
    elements.set(id, node);
    return node;
  }
  const document = {
    getElementById: element, querySelector: () => element('zone'),
    createElement: () => element('canvas'), addEventListener: (name, fn) => { document[name] = fn; },
  };
  let stopped = 0;
  const stream = {getTracks: () => [{stop() { stopped++; }}], getVideoTracks: () => [{addEventListener() {}}]};
  const requests = [];
  const window = {
    document, isSecureContext: secure, addEventListener() {}, matchMedia: () => ({matches: mobile}),
    location: {origin: 'http://localhost', href: 'http://localhost/user/detect/', assign: value => requests.push(value)},
  };
  class FormData {
    constructor() { this.fields = {}; }
    set(key, file) { this.fields[key] = file; }
  }
  class File {
    constructor(parts, name, options) { this.name = name; this.type = options.type; this.size = 1000; }
  }
  const context = {window, document, navigator: {mediaDevices: {getUserMedia: getUserMedia || (async () => stream)}},
    URL: Object.assign(URL, {createObjectURL: () => 'blob:test', revokeObjectURL() {}}),
    FormData, File, Float32Array, Date,
    FileReader: class { readAsDataURL() { this.result = 'data:image/jpeg;base64,preview'; this.onload?.(); } },
    fetch: fetch || (async (url, options) => {
      requests.push(options.body.fields.leaf_image);
      return {ok: true, headers: {get: () => 'application/json'}, json: async () => ({success: true, redirect_url: '/user/result/?session_id=1'})};
    }),
  };
  element('detectForm').dataset = {maxUploadBytes:String(maxUploadMB * 1024 * 1024)};
  element('detectForm').action = 'http://localhost/user/detect/';
  vm.runInNewContext(fs.readFileSync('./static/js/leaf-camera.js', 'utf8'), context);
  return {element, requests, stream, document, window, stopped: () => stopped};
}

test('rear camera capture becomes a reviewed file submitted to detection', async () => {
  let constraints;
  const ui = setup({getUserMedia: async c => { constraints = c; return ui.stream; }});
  await ui.element('openCamera').emit('click');
  assert.equal(constraints.video.facingMode.ideal, 'environment');
  assert.equal(constraints.audio, false);
  assert.equal(ui.element('cameraConnectionLabel').textContent, 'Live preview');
  await ui.element('capturePhoto').emit('click');
  assert.equal(ui.stopped(), 1);
  assert.equal(ui.element('cameraConnectionLabel').textContent, 'Camera off');
  assert.match(ui.element('selectedFileName').textContent, /^leaf-camera-/);
  assert.match(ui.element('photoQuality').textContent, /may be blurred/);
  await ui.element('detectForm').emit('submit');
  assert.equal(ui.requests[0].type, 'image/jpeg');
  assert.equal(ui.requests[1], 'http://localhost/user/result/?session_id=1');
});

test('full-screen capture and scan submits the captured photo directly', async () => {
  const ui = setup();
  await ui.element('openCamera').emit('click');
  assert.equal(ui.element('liveCameraPanel').open, true);
  await ui.element('captureAndScan').emit('click');
  await new Promise(setImmediate);
  assert.equal(ui.element('liveCameraPanel').open, false);
  assert.equal(ui.requests[0].type, 'image/jpeg');
  assert.equal(ui.requests[1], 'http://localhost/user/result/?session_id=1');
});

test('private scan displays only in the current page and clears the selected photo', async () => {
  const ui = setup({fetch: async () => ({ok: true,
    headers: {get: () => 'application/json'},
    json: async () => ({success: true, private_scan: true, html: '<p>Private result</p>'}),
  })});
  ui.element('leafImage').files = [{type: 'image/jpeg', name: 'leaf.jpg', size: 1000}];
  await ui.element('leafImage').emit('change');
  await ui.element('detectForm').emit('submit');
  assert.equal(ui.element('privateScanResult').innerHTML, '<p>Private result</p>');
  assert.equal(ui.element('privateScanResult').focused, true);
  assert.equal(ui.element('detectForm').classList.contains('d-none'), true);
  assert.equal(ui.element('detectHeading').classList.contains('d-none'), true);
  assert.equal(ui.element('btnAnalyze').disabled, false);
  assert.equal(ui.element('uploadPreviewPanel').classList.contains('d-none'), true);
  assert.equal(ui.requests.length, 0);
  await ui.element('detectForm').emit('submit');
  assert.match(ui.element('uploadError').textContent, /Choose or capture/);
});

test('upload uses a normal response and finishes the loader before navigation', async () => {
  const lifecycle = [];
  const ui = setup({fetch: async (_url, options) => {
    assert.equal(options.headers['X-Scan-Progress'], undefined);
    return {ok: true, headers: {get: () => 'application/json'}};
  }});
  ui.window.VedantaScanProgress = {
    start() { lifecycle.push('start'); },
    async readResponse() { lifecycle.push('read'); return {success: true, redirect_url: '/user/result/?session_id=9'}; },
    async complete() { assert.equal(ui.requests.length, 0); lifecycle.push('complete'); },
    fail() { lifecycle.push('fail'); },
  };
  ui.element('leafImage').files = [{type: 'image/jpeg', name: 'leaf.jpg', size: 1000}];
  await ui.element('leafImage').emit('change');
  await ui.element('detectForm').emit('submit');
  assert.deepEqual(lifecycle, ['start', 'read', 'complete']);
  assert.equal(ui.requests[0], 'http://localhost/user/result/?session_id=9');
});

test('failed streamed scans dismiss the loader and keep the photo for retry', async () => {
  let failed = false, completed = false;
  const ui = setup({fetch: async () => ({ok: true, headers: {get: () => 'application/x-ndjson'}})});
  ui.window.VedantaScanProgress = {
    start() {}, async readResponse() { const error = new Error('Scan failed'); error.publicMessage = 'Please retry.'; throw error; },
    complete() { completed = true; }, fail() { failed = true; },
  };
  ui.element('leafImage').files = [{type: 'image/jpeg', name: 'leaf.jpg', size: 1000}];
  await ui.element('leafImage').emit('change');
  await ui.element('detectForm').emit('submit');
  assert.equal(failed, true); assert.equal(completed, false);
  assert.equal(ui.element('uploadError').textContent, 'Please retry.');
  assert.equal(ui.element('btnAnalyze').disabled, false);
  assert.equal(ui.element('uploadPreviewPanel').classList.contains('d-none'), false);
});

test('timed-out scans show a retry message and release the loader', async () => {
  let stop = false, cleared = false;
  const ui = setup({fetch: async (_url, options) => {
    assert.ok(options.signal);
    const error = new Error('Timed out'); error.name = 'AbortError'; throw error;
  }});
  ui.window.AbortController = class { constructor() {this.signal = {};} abort() {} };
  ui.window.setTimeout = () => 1;
  ui.window.clearTimeout = () => { cleared = true; };
  ui.window.VedantaScanProgress = {start() {}, fail() { stop = true; }};
  ui.element('leafImage').files = [{type: 'image/jpeg', name: 'leaf.jpg', size: 1000}];
  await ui.element('leafImage').emit('change');
  await ui.element('detectForm').emit('submit');
  assert.match(ui.element('uploadError').textContent, /took too long/);
  assert.equal(ui.element('btnAnalyze').disabled, false);
  assert.equal(stop, true); assert.equal(cleared, true);
});

test('escape closes the full-screen camera and releases the stream', async () => {
  const ui = setup();
  await ui.element('openCamera').emit('click');
  await ui.element('liveCameraPanel').emit('cancel');
  assert.equal(ui.element('liveCameraPanel').open, false);
  assert.equal(ui.stopped(), 1);
});

test('denied camera permission leaves upload available', async () => {
  const ui = setup({getUserMedia: async () => { throw {name: 'NotAllowedError'}; }});
  await ui.element('openCamera').emit('click');
  assert.match(ui.element('cameraStatus').textContent, /permission was denied/);
  assert.equal(ui.element('openCamera').disabled, false);
  const input = ui.element('leafImage');
  input.files = [{type: 'image/png', name: 'leaf.png', size: 1000}];
  await input.emit('change');
  await ui.element('detectForm').emit('submit');
  assert.equal(ui.requests[0].name, 'leaf.png');
});

test('retake clears the old photo and reopens the camera', async () => {
  const ui = setup();
  await ui.element('openCamera').emit('click');
  await ui.element('capturePhoto').emit('click');
  await ui.element('retakePhoto').emit('click');
  await ui.element('detectForm').emit('submit');
  assert.match(ui.element('uploadError').textContent, /Choose or capture/);
  assert.equal(ui.requests.length, 0);
});

test('camera stops on page hide and secure-context fallback is informative', async () => {
  const ui = setup();
  await ui.element('openCamera').emit('click');
  ui.document.hidden = true;
  ui.document.visibilitychange();
  assert.equal(ui.stopped(), 1);
  const insecure = setup({secure: false});
  await insecure.element('openCamera').emit('click');
  assert.match(insecure.element('cameraStatus').textContent, /HTTPS or localhost/);
});

test('scan failure preserves photo and re-enables scanning', async () => {
  const ui = setup({fetch: async () => { throw new Error('offline'); }});
  ui.element('leafImage').files = [{type: 'image/jpeg', name: 'leaf.jpg', size: 1000}];
  await ui.element('leafImage').emit('change');
  await ui.element('detectForm').emit('submit');
  assert.equal(ui.element('btnAnalyze').disabled, false);
  assert.match(ui.element('uploadError').textContent, /photo is still selected/);
  assert.equal(ui.element('selectedFileName').textContent, 'leaf.jpg');
});

test('closing while permission is pending releases any late camera stream', async () => {
  let grant;
  const ui = setup({getUserMedia: () => new Promise(resolve => { grant = resolve; })});
  const opening = ui.element('openCamera').emit('click');
  ui.document.hidden = true;
  ui.document.visibilitychange();
  grant(ui.stream);
  await opening;
  assert.equal(ui.stopped(), 1);
  assert.equal(ui.element('leafCameraVideo').srcObject, null);
});

test('invalid replacement cannot accidentally scan the previously selected photo', async () => {
  const ui = setup();
  ui.element('leafImage').files = [{type: 'image/jpeg', name: 'leaf.jpg', size: 1000}];
  await ui.element('leafImage').emit('change');
  ui.element('leafImage').files = [{type: 'image/jpeg', name: 'huge.jpg', size: 11 * 1024 * 1024}];
  await ui.element('leafImage').emit('change');
  assert.match(ui.element('uploadError').textContent, /no larger than 10 MB/);
  await ui.element('detectForm').emit('submit');
  assert.equal(ui.requests.length, 0);
});

test('upload keeps the selected input until the photo preview is ready', async () => {
  const ui = setup();
  const input = ui.element('leafImage');
  input.value = 'C:/fakepath/leaf.jpg';
  input.files = [{type: 'image/jpeg', name: 'leaf.jpg', size: 1000}];
  await input.emit('change');
  assert.equal(input.value, 'C:/fakepath/leaf.jpg');
  assert.equal(ui.element('uploadPreviewPanel').classList.contains('d-none'), false);
  await ui.element('removePhoto').emit('click');
  assert.equal(input.value, '');
});

test('Android-style file with missing MIME type still previews and scans', async () => {
  const ui = setup();
  ui.element('leafImage').files = [{type: '', name: 'leaf.JPG', size: 1000}];
  await ui.element('leafImage').emit('change');
  assert.equal(ui.element('selectedFileName').textContent, 'leaf.JPG');
  await ui.element('detectForm').emit('submit');
  assert.equal(ui.requests[0].type, 'image/jpeg');
});

test('failed mobile blob preview falls back to a data URL', async () => {
  const ui = setup({mobile: true, blobPreviewFails: true});
  ui.element('leafImage').files = [{type: 'image/jpeg', name: 'leaf.jpg', size: 1000}];
  await ui.element('leafImage').emit('change');
  assert.match(ui.element('imagePreview').src, /^data:image\/jpeg/);
  assert.equal(ui.element('uploadPreviewPanel').classList.contains('d-none'), false);
  await ui.element('detectForm').emit('submit');
  assert.equal(ui.requests[0].name, 'leaf.jpg');
});

test('insecure mobile camera offers native photo capture and accepts its result', async () => {
  const ui = setup({mobile: true, secure: false});
  await ui.element('openCamera').emit('click');
  assert.equal(ui.element('nativeCameraFallback').classList.contains('d-none'), false);
  ui.element('nativeCameraInput').files = [{type: 'image/jpeg', name: 'camera.jpg', size: 1000}];
  await ui.element('nativeCameraInput').emit('change');
  assert.equal(ui.element('retakePhoto').classList.contains('d-none'), false);
  await ui.element('detectForm').emit('submit');
  assert.equal(ui.requests[0].name, 'camera.jpg');
});

test('camera upload validation follows the saved server limit', async () => {
  const small = setup({maxUploadMB:5});
  small.element('leafImage').files = [{type:'image/jpeg',name:'leaf.jpg',size:6*1024*1024}];
  await small.element('leafImage').emit('change');
  assert.match(small.element('uploadError').textContent,/no larger than 5 MB/);
  await small.element('detectForm').emit('submit');
  assert.equal(small.requests.length,0);
  const large = setup({maxUploadMB:15});
  large.element('leafImage').files = [{type:'image/jpeg',name:'leaf.jpg',size:11*1024*1024}];
  await large.element('leafImage').emit('change');
  await large.element('detectForm').emit('submit');
  assert.equal(large.requests[0].size,11*1024*1024);
});
