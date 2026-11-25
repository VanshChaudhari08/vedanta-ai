(function (root) {
  'use strict';

  // Advisory checks on a small center sample, not a disease or leaf detector.
  function measureQuality(pixels, width, height) {
    const gray = new Float32Array(width * height);
    let sum = 0, dark = 0, bright = 0;
    for (let i = 0; i < gray.length; i++) {
      const v = 0.299 * pixels[i * 4] + 0.587 * pixels[i * 4 + 1] + 0.114 * pixels[i * 4 + 2];
      gray[i] = v;
      sum += v;
      if (v < 25) dark++;
      if (v > 245) bright++;
    }
    let lapSum = 0, lapSq = 0, count = 0;
    for (let y = 1; y < height - 1; y++) {
      for (let x = 1; x < width - 1; x++) {
        const i = y * width + x;
        const lap = gray[i - 1] + gray[i + 1] + gray[i - width] + gray[i + width] - 4 * gray[i];
        lapSum += lap;
        lapSq += lap * lap;
        count++;
      }
    }
    const mean = sum / gray.length;
    const sharpness = count ? lapSq / count - (lapSum / count) ** 2 : 0;
    return {
      lighting: mean < 55 || dark / gray.length > 0.65 ? 'dark'
        : mean > 225 || bright / gray.length > 0.65 ? 'bright' : 'ok',
      possiblyBlurred: sharpness < 35,
    };
  }
  if (typeof module !== 'undefined' && module.exports) module.exports = {measureQuality};
  if (!root.document) return;

  const ui = (text, values) => root.VedantaI18n?.t(text, values) || (values ? text.replace(/%\((\w+)\)s/g, (_, key) => String(values[key])) : text);
  const byId = id => document.getElementById(id);
  const form = byId('detectForm');
  if (!form) return;
  const maxUploadBytes = Number(form.dataset?.maxUploadBytes) || 10 * 1024 * 1024;
  if (form.dataset?.cameraReady) return;
  if (form.dataset) form.dataset.cameraReady = 'true';
  const input = byId('leafImage');
  const preview = byId('imagePreview');
  const video = byId('leafCameraVideo');
  const capture = byId('capturePhoto');
  const scanCapture = byId('captureAndScan');
  const cameraPanel = byId('liveCameraPanel');
  const open = byId('openCamera');
  const quality = byId('photoQuality');
  const error = byId('uploadError');
  let stream = null, selectedFile = null, previewUrl = null;
  let cameraRequest = 0, selectionRequest = 0, submitting = false, capturing = false;

  function setCameraState(state) {
    cameraPanel.setAttribute('data-state', state);
    const label = byId('cameraConnectionLabel');
    if (label) label.textContent = ui({starting: 'Connecting camera', ready: 'Live preview', capturing: 'Taking photo', idle: 'Camera off'}[state]);
  }
  function cameraMessage(text, danger = false) {
    text = ui(text);
    byId('cameraStatus').textContent = text;
    byId('cameraStatus').className = 'small mb-2 ' + (danger ? 'text-danger' : 'text-secondary');
    byId('cameraLiveStatus').textContent = text;
    if (root.matchMedia?.('(max-width: 1023.98px)').matches) {
      byId('nativeCameraFallback').classList.toggle('d-none', !danger);
    }
  }
  function stopCamera() {
    cameraRequest++;
    setCameraState('idle');
    if (stream) stream.getTracks().forEach(track => track.stop());
    stream = null;
    video.srcObject = null;
    capture.disabled = true;
    scanCapture.disabled = true;
    open.disabled = false;
    open.classList.remove('d-none');
    if (cameraPanel.open && cameraPanel.close) cameraPanel.close();
    cameraPanel.removeAttribute('open');
    cameraPanel.classList.add('d-none');
    byId('cameraPlaceholder').classList.remove('d-none');
  }
  async function openCamera() {
    if (submitting) return;
    stopCamera();
    const request = cameraRequest;
    if (!root.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
      cameraMessage('Live camera needs HTTPS or localhost and a supported browser. You can still choose a photo to upload.', true);
      return;
    }
    open.disabled = true;
    setCameraState('starting');
    cameraPanel.classList.remove('d-none');
    if (cameraPanel.showModal) cameraPanel.showModal();
    else cameraPanel.setAttribute('open', '');
    byId('closeCamera').focus?.();
    cameraMessage('Allow camera access to see your leaf.');
    try {
      const next = await navigator.mediaDevices.getUserMedia({
        audio: false,
        video: {facingMode: {ideal: 'environment'}, width: {ideal: 1280}, height: {ideal: 960}},
      });
      if (request !== cameraRequest) {
        next.getTracks().forEach(track => track.stop());
        return;
      }
      stream = next;
      video.srcObject = stream;
      byId('cameraPlaceholder').classList.add('d-none');
      open.classList.add('d-none');
      await video.play();
      if (request !== cameraRequest) return;
      capture.disabled = !video.videoWidth;
      scanCapture.disabled = capture.disabled;
      setCameraState(capture.disabled ? 'starting' : 'ready');
      cameraMessage('Center one leaf. Capture to review, or capture and scan.');
      const track = stream.getVideoTracks()[0];
      track.addEventListener('ended', () => {
        if (stream === next) { stopCamera(); cameraMessage('Camera disconnected. Open it again or choose an image.', true); }
      }, {once: true});
    } catch (cause) {
      if (request !== cameraRequest) return;
      stopCamera();
      const messages = {
        NotAllowedError: 'Camera permission was denied. Allow camera access in your browser, or choose an image.',
        NotFoundError: 'No camera was found. Choose a leaf image instead.',
        NotReadableError: 'Camera is busy or unavailable. Close other camera apps and try again.',
      };
      cameraMessage(messages[cause.name] || 'Could not open the camera. Try again or choose an image.', true);
    }
  }

  function assessPhoto() {
    try {
      const canvas = document.createElement('canvas');
      canvas.width = 192;
      canvas.height = 192;
      const ctx = canvas.getContext('2d', {willReadFrequently: true});
      ctx.drawImage(preview, preview.naturalWidth * 0.15, preview.naturalHeight * 0.15,
        preview.naturalWidth * 0.7, preview.naturalHeight * 0.7, 0, 0, 192, 192);
      const check = measureQuality(ctx.getImageData(0, 0, 192, 192).data, 192, 192);
      const notes = [];
      if (check.lighting === 'dark') notes.push(ui('Lighting: image looks dark. Try more even light.'));
      if (check.lighting === 'bright') notes.push(ui('Lighting: image looks overexposed. Avoid glare.'));
      if (check.possiblyBlurred) notes.push(ui('Focus: image may be blurred or lack detail. Check the leaf edges.'));
      if (Math.min(preview.naturalWidth, preview.naturalHeight) < 320) notes.push(ui('Resolution: a larger close-up may show more detail.'));
      quality.textContent = notes.length ? notes.join(' ') + ' ' + ui('You can retake or continue.')
        : ui('Lighting and edge detail look suitable. Review the leaf before scanning.');
      quality.className = 'px-3 pb-3 bg-light small ' + (notes.length ? 'text-warning-emphasis' : 'text-success');
    } catch (_) {
      quality.textContent = ui('Quality check unavailable. Review the image before scanning.');
    }
  }
  function clearPhoto(preserveInput = false) {
    if (submitting) return;
    selectionRequest++;
    selectedFile = null;
    if (!preserveInput) input.value = '';
    preview.removeAttribute('src');
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = null;
    byId('uploadPreviewPanel').classList.add('d-none');
    byId('retakePhoto').classList.add('d-none');
    quality.textContent = '';
    error.textContent = ui('');
    byId('scanLaserBeam')?.classList.add('d-none');
  }
  function selectPhoto(file, fromCamera = false, scanAfterCapture = false) {
    if (submitting || !file) return;
    if (!file.type || file.type === 'application/octet-stream') {
      const extension = file.name.split('.').pop().toLowerCase();
      const type = {jpg: 'image/jpeg', jpeg: 'image/jpeg', png: 'image/png', webp: 'image/webp'}[extension];
      if (type) file = new File([file], file.name, {type});
    }
    if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type) || file.size > maxUploadBytes) {
      clearPhoto();
      error.textContent = ui('Choose a JPG, PNG, or WEBP image no larger than %(limit)s MB.', {limit:maxUploadBytes / 1024 / 1024});
      return;
    }
    clearPhoto(true);
    const request = selectionRequest;
    stopCamera();
    previewUrl = URL.createObjectURL(file);
    preview.onload = () => {
      if (request !== selectionRequest) return;
      selectedFile = file;
      byId('selectedFileName').textContent = file.name;
      byId('uploadPreviewPanel').classList.remove('d-none');
      byId('retakePhoto').classList.toggle('d-none', !fromCamera);
      cameraMessage(fromCamera ? 'Photo captured. Review it before scanning, or retake it.' : 'Image selected. Review it before scanning.');
      assessPhoto();
      if (root.matchMedia?.('(max-width: 1023.98px)').matches) {
        byId('uploadPreviewPanel').scrollIntoView?.({block: 'center', behavior: 'smooth'});
      }
      if (scanAfterCapture) form.requestSubmit();
    };
    let triedDataUrl = false;
    preview.onerror = () => {
      if (request !== selectionRequest) return;
      if (!triedDataUrl && typeof FileReader !== 'undefined') {
        triedDataUrl = true;
        const reader = new FileReader();
        reader.onload = () => { if (request === selectionRequest) preview.src = reader.result; };
        reader.onerror = () => { if (request === selectionRequest) { clearPhoto(); error.textContent = ui('This image could not be opened. Choose a JPG, PNG or WEBP photo.'); } };
        reader.readAsDataURL(file);
        return;
      }
      clearPhoto();
      error.textContent = ui('This image could not be opened. Choose a JPG, PNG or WEBP photo.');
    };
    preview.src = previewUrl;
  }
  async function capturePhoto(scanAfterCapture = false) {
    if (!stream || !video.videoWidth || capturing) return;
    capturing = true;
    setCameraState('capturing');
    cameraMessage('Taking your photo. Hold steady...');
    capture.disabled = true;
    scanCapture.disabled = true;
    const request = cameraRequest;
    const selection = selectionRequest;
    try {
      const canvas = document.createElement('canvas');
      canvas.width = video.videoWidth;
      canvas.height = video.videoHeight;
      canvas.getContext('2d').drawImage(video, 0, 0);
      const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg', 0.92));
      if (request !== cameraRequest || selection !== selectionRequest) return;
      if (!blob) throw new Error('Capture failed');
      selectPhoto(new File([blob], 'leaf-camera-' + Date.now() + '.jpg', {type: 'image/jpeg'}), true, scanAfterCapture);
    } catch (_) {
      cameraMessage('Could not capture the photo. Please try again.', true);
    } finally {
      capturing = false;
      if (stream) setCameraState('ready');
      capture.disabled = !stream;
      scanCapture.disabled = !stream;
    }
  }

  open.addEventListener('click', openCamera);
  byId('nativeCameraFallback').addEventListener('click', () => {
    byId('nativeCameraInput').value = '';
    byId('nativeCameraInput').click();
  });
  byId('nativeCameraInput').addEventListener('change', () => selectPhoto(byId('nativeCameraInput').files?.[0], true));
  byId('closeCamera').addEventListener('click', () => { stopCamera(); cameraMessage('Camera closed.'); });
  capture.addEventListener('click', () => capturePhoto());
  scanCapture.addEventListener('click', () => capturePhoto(true));
  cameraPanel.addEventListener('cancel', event => { event.preventDefault(); stopCamera(); cameraMessage('Camera closed.'); });
  byId('retakePhoto').addEventListener('click', () => { clearPhoto(); openCamera(); });
  byId('removePhoto').addEventListener('click', () => clearPhoto());
  input.addEventListener('change', () => selectPhoto(input.files?.[0]));
  video.addEventListener('loadeddata', () => {
    capture.disabled = !stream || !video.videoWidth;
    scanCapture.disabled = capture.disabled;
    if (stream && !capture.disabled && !capturing) setCameraState('ready');
  });
  const zone = document.querySelector('[data-drop-zone]');
  ['dragenter', 'dragover'].forEach(name => zone.addEventListener(name, event => { event.preventDefault(); zone.classList.add('dragover'); }));
  ['dragleave', 'drop'].forEach(name => zone.addEventListener(name, event => { event.preventDefault(); zone.classList.remove('dragover'); }));
  zone.addEventListener('drop', event => selectPhoto(event.dataTransfer?.files?.[0]));
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) { stopCamera(); cameraMessage('Camera paused. Open it again when ready.'); }
  });
  root.addEventListener('pagehide', () => { stopCamera(); if (previewUrl) URL.revokeObjectURL(previewUrl); });

  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (submitting) return;
    if (!selectedFile) { error.textContent = ui('Choose or capture a leaf image and wait for its preview before scanning.'); return; }
    const data = new FormData(form);
    data.set('leaf_image', selectedFile, selectedFile.name);
    submitting = true;
    stopCamera();
    error.textContent = ui('');
    form.setAttribute('aria-busy', 'true');
    byId('btnAnalyze').disabled = true;
    byId('btnAnalyze').textContent = ui('Detecting leaf condition...');
    byId('scanProgress').classList.remove('d-none');
    root.VedantaScanProgress?.start();
    const controller = root.AbortController ? new root.AbortController() : null;
    const requestTimeout = controller ? root.setTimeout(() => controller.abort(), 180000) : null;
    try {
      const response = await fetch(form.action, {
        method: 'POST', body: data, credentials: 'same-origin', headers: {'X-Requested-With': 'XMLHttpRequest'},
        ...(controller ? {signal: controller.signal} : {}),
      });
      if (response.redirected && new URL(response.url).pathname === '/login/') {
        root.VedantaScanProgress?.fail();
        root.location.assign(response.url);
        return;
      }
      const contentType = response.headers.get('content-type') || '';
      if (!contentType.includes('application/json') && !contentType.includes('application/x-ndjson')) throw new Error('Scan failed');
      const result = root.VedantaScanProgress ? await root.VedantaScanProgress.readResponse(response) : await response.json();
      if (!response.ok) { const failure = new Error('Scan failed'); failure.publicMessage = result.error; throw failure; }
      if (!result.success) throw new Error('Scan failed');
      if (result.private_scan && typeof result.html === 'string') {
        await root.VedantaScanProgress?.complete();
        const panel = byId('privateScanResult');
        panel.innerHTML = result.html;
        panel.classList.remove('d-none');
        submitting = false;
        clearPhoto();
        form.removeAttribute('aria-busy');
        byId('btnAnalyze').disabled = false;
        byId('btnAnalyze').textContent = ui('Analyze Image with AI Model');
        byId('scanProgress').classList.add('d-none');
        byId('scanLaserBeam')?.classList.add('d-none');
        form.classList.add('d-none');
        byId('detectHeading')?.classList.add('d-none');
        panel.focus();
        panel.scrollIntoView?.({block: 'start'});
        return;
      }
      if (!result.redirect_url) throw new Error('Scan failed');
      const destination = new URL(result.redirect_url, root.location.href);
      if (destination.origin !== root.location.origin) throw new Error('Invalid result URL');
      await root.VedantaScanProgress?.complete();
      root.location.assign(destination.href);
    } catch (failure) {
      error.textContent = failure.name === 'AbortError' ? ui('The scan took too long. Your photo is still selected; please try again.') : failure.publicMessage || ui('The scan could not finish. Your photo is still selected; please try again.');
      submitting = false;
      form.removeAttribute('aria-busy');
      byId('btnAnalyze').disabled = false;
      byId('btnAnalyze').textContent = ui('Analyze Image with AI Model');
      byId('scanProgress').classList.add('d-none');
      byId('scanLaserBeam')?.classList.add('d-none');
      root.VedantaScanProgress?.fail();
    } finally {
      if (requestTimeout !== null) root.clearTimeout(requestTimeout);
    }
  });
})(typeof window !== 'undefined' ? window : globalThis);
