(function (root) {
  'use strict';
  const ui = text => root.VedantaI18n?.t(text) || text;
  const panel = document.getElementById('scanProgress');
  const canvas = document.getElementById('scanLoaderCanvas');
  const pill = document.getElementById('scanLoaderPercent');
  const message = document.getElementById('scanLoaderMessage');
  if (!panel || !canvas || !pill || !message) return;
  const ctx = canvas.getContext('2d');
  const motion = root.matchMedia('(prefers-reduced-motion: reduce)');
  const blobs = [
    {fx:.23,fy:.31,px:0,py:1.2,ax:.34,ay:.33,r:.15,w:1},
    {fx:.17,fy:.27,px:2.1,py:.4,ax:.38,ay:.36,r:.13,w:.9},
    {fx:.29,fy:.19,px:4,py:2.6,ax:.30,ay:.38,r:.16,w:.85},
    {fx:.13,fy:.35,px:5.3,py:3.9,ax:.40,ay:.30,r:.12,w:.7},
  ];
  let running = false, percent = 0, frame = null, started = 0, width = 0, height = 0, previousFocus;
  let targetPercent = 0, counterTimer = null, completed = null;
  function resize() {
    if (!ctx) return;
    const rect = canvas.getBoundingClientRect();
    width = rect.width; height = rect.height;
    const ratio = Math.min(root.devicePixelRatio || 1, 3);
    canvas.width = Math.round(width * ratio); canvas.height = Math.round(height * ratio);
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  }
  function draw(now) {
    frame = null;
    if (!running || !ctx) return;
    const t = motion.matches ? 0 : (now - started) / 1000;
    const p = percent / 100;
    ctx.clearRect(0, 0, width, height);
    ctx.fillStyle = '#000'; ctx.fillRect(0, 0, width, height);
    const padX = width * .075, padTop = height * .035;
    const gx = (width - padX * 2) / 18, gy = height * .85 / 25;
    const unit = Math.min(gx, gy), energy = .22 + .55 * Math.pow(p, .8);
    for (let j = 0; j < 26; j++) for (let i = 0; i < 19; i++) {
      const u = i / 18, v = j / 25;
      let glow = 0;
      for (const b of blobs) {
        const cx = .5 + b.ax * Math.sin(t * b.fx * Math.PI * .8 + b.px);
        const cy = .5 + b.ay * Math.sin(t * b.fy * Math.PI * .8 + b.py);
        const dx = (u - cx) * .78, dy = (v - cy) * 1.04;
        glow += b.w * Math.exp(-(dx * dx + dy * dy) / (2 * b.r * b.r));
      }
      glow = Math.min(1, glow * energy * (.88 + .12 * Math.sin(t * 2.1)) + (percent === 100 ? .3 : 0));
      const alpha = .045 + glow * .955, radius = unit * (.04 + .115 * Math.pow(glow, .9));
      const x = padX + i * gx, y = padTop + j * gy;
      ctx.fillStyle = `rgba(${Math.round(22 + 38 * glow * glow)},${Math.round(70 + 75 * glow)},${Math.round(38 + 30 * glow)},${.28 + .72 * alpha})`;
      ctx.globalAlpha = Math.min(1, .25 + alpha * 1.1);
      ctx.beginPath(); ctx.arc(x, y, Math.max(radius, unit * .035), 0, Math.PI * 2); ctx.fill();
      if (glow > .6) {
        ctx.globalAlpha = (glow - .6) * .22; ctx.fillStyle = 'rgb(34,110,58)';
        ctx.beginPath(); ctx.arc(x, y, radius * 1.9, 0, Math.PI * 2); ctx.fill();
      }
    }
    ctx.globalAlpha = 1;
    if (!motion.matches && !document.hidden) frame = root.requestAnimationFrame(draw);
  }
  function paintPercent() {
    pill.textContent = percent + '%';
    pill.setAttribute('aria-valuenow', String(percent));
    pill.classList.toggle('done', percent === 100);
    if (percent === 99 && targetPercent === 99) message.textContent = ui('Still processing. Your result will appear when analysis finishes.');
    if (running && frame === null) draw(root.performance.now());
    if (percent === 100 && completed) { const resolve = completed; completed = null; resolve(); }
  }
  function countUp() {
    counterTimer = null;
    if (!running) return;
    // A uniform display estimate; only a successful result unlocks 100%.
    percent = document.hidden ? targetPercent : Math.min(targetPercent, percent + 1);
    paintPercent();
    if (percent < targetPercent) counterTimer = root.setTimeout(countUp, 140);
  }
  function update(value, text) {
    if (!Number.isFinite(value)) return;
    if (text) message.textContent = text;
  }
  function stop() {
    running = false;
    if (counterTimer !== null) root.clearTimeout(counterTimer);
    counterTimer = null;
    if (completed) { const resolve = completed; completed = null; resolve(); }
    if (frame !== null) root.cancelAnimationFrame(frame);
    frame = null;
    panel.classList.add('d-none');
    document.getElementById('detectForm')?.classList.remove('scan-is-running');
    document.getElementById('uploadPreviewPanel')?.classList.remove('d-none');
    if (previousFocus?.isConnected) previousFocus.focus();
  }
  async function readResponse(response) {
    if (!response.headers.get('content-type')?.includes('application/x-ndjson')) return response.json();
    let result = null;
    function receive(line) {
      if (!line.trim()) return;
      const event = JSON.parse(line);
      if (event.type === 'progress') update(event.percent, event.message);
      else if (event.type === 'error') { const failure = new Error('Scan failed'); failure.publicMessage = event.error; throw failure; }
      else if (event.type === 'result') result = event;
    }
    if (response.body?.getReader) {
      const reader = response.body.getReader(), decoder = new TextDecoder();
      let buffer = '';
      try {
        while (true) {
          const chunk = await reader.read();
          buffer += decoder.decode(chunk.value, {stream: !chunk.done});
          const lines = buffer.split('\n'); buffer = lines.pop();
          lines.forEach(receive);
          if (result) break;
          if (chunk.done) break;
        }
        receive(buffer);
      } finally {
        // A final result is sufficient; do not wait for a mobile connection's
        // stream shutdown before displaying it.
        reader.cancel().catch(() => {});
        reader.releaseLock();
      }
    } else (await response.text()).split('\n').forEach(receive);
    if (!result?.success) throw new Error('Scan result missing');
    return result;
  }
  root.VedantaScanProgress = {
    start() {
      stop(); previousFocus = document.activeElement; running = true; percent = 0; targetPercent = 99;
      document.getElementById('uploadPreviewPanel')?.classList.add('d-none');
      document.getElementById('detectForm')?.classList.add('scan-is-running');
      panel.classList.remove('d-none');
      started = root.performance.now(); resize(); update(0, ui('Starting scan...')); paintPercent();
      counterTimer = root.setTimeout(countUp, 140);
      panel.focus();
      panel.scrollIntoView?.({block: 'nearest'});
    },
    readResponse,
    async complete() {
      targetPercent = 100;
      update(100, ui('Scan ready'));
      if (percent < 100 && counterTimer === null) counterTimer = root.setTimeout(countUp, 140);
      if (percent < 100) await new Promise(resolve => { completed = resolve; });
      await new Promise(resolve => root.setTimeout(resolve, 180));
      stop();
    },
    fail: stop,
  };
  root.addEventListener('resize', () => { if (running) { resize(); if (frame === null) draw(root.performance.now()); } });
  if (root.ResizeObserver) new root.ResizeObserver(() => {
    if (running) { resize(); if (frame === null) draw(root.performance.now()); }
  }).observe(canvas);
  root.addEventListener('pagehide', stop);
  document.addEventListener('visibilitychange', () => {
    if (running && document.hidden) {
      if (counterTimer !== null) root.clearTimeout(counterTimer);
      counterTimer = null;
      countUp();
    }
    if (document.hidden && frame !== null) { root.cancelAnimationFrame(frame); frame = null; }
    else if (running && frame === null) draw(root.performance.now());
  });
  motion.addEventListener('change', () => { if (frame !== null) root.cancelAnimationFrame(frame); frame = null; if (running) draw(root.performance.now()); });
})(window);
