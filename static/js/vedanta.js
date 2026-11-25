document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('.profile-hover').forEach(profile => {
    const trigger = profile.querySelector('.profile-hover-trigger');
    if (!trigger) return;
    const close = () => {
      profile.classList.remove('is-open');
      trigger.setAttribute('aria-expanded', 'false');
    };
    trigger.addEventListener('click', () => {
      const opened = profile.classList.toggle('is-open');
      trigger.setAttribute('aria-expanded', String(opened));
    });
    document.addEventListener('click', event => { if (!profile.contains(event.target)) close(); });
    profile.addEventListener('focusout', event => { if (!profile.contains(event.relatedTarget)) close(); });
    profile.addEventListener('keydown', event => {
      if (event.key === 'Escape') { close(); trigger.focus(); }
    });
  });
  const root = document.documentElement;
  window.VedantaTheme?.initialize();

  const publicNavbar = document.querySelector('[data-public-navbar]');
  const updateNavbar = () => publicNavbar?.classList.toggle('nav-scrolled', window.scrollY > 16);
  updateNavbar();
  window.addEventListener('scroll', updateNavbar, { passive: true });
  document.querySelectorAll('.navbar-center .nav-link, .mobile-nav-links a').forEach(link => {
    const href = link.getAttribute('href');
    const active = href === '/' ? window.location.pathname === '/' : href && window.location.pathname.startsWith(href);
    link.classList.toggle('active', Boolean(active));
    if (active) link.setAttribute('aria-current', 'page');
  });
  const currentPath = window.location.pathname;
  document.querySelectorAll('.app-sidebar .nav-link, .offcanvas .nav-link').forEach(link => {
    const href = link.getAttribute('href');
    if (href && href !== '/' && currentPath.startsWith(href)) link.classList.add('active');
  });

  document.querySelectorAll('.needs-validation').forEach(form => form.addEventListener('submit', event => {
    if (!form.checkValidity()) { event.preventDefault(); event.stopPropagation(); }
    form.classList.add('was-validated');
  }));

  const input = document.querySelector('#leafImage:not([data-camera-enhanced])');
  const preview = document.querySelector('#imagePreview');
  const previewPanel = document.querySelector('#uploadPreviewPanel');
  const fileName = document.querySelector('#selectedFileName');
  const uploadError = document.querySelector('#uploadError');
  const zone = document.querySelector('[data-drop-zone]');
  const adjustmentInputs = [...document.querySelectorAll('[data-image-adjustment]')];
  const adjustmentReset = document.querySelector('[data-reset-adjustments]');
  const imageAdjustments = { brightness: 100, contrast: 100, saturate: 100 };
  const imageFilter = () => `brightness(${imageAdjustments.brightness}%) contrast(${imageAdjustments.contrast}%) saturate(${imageAdjustments.saturate}%)`;
  const applyImageAdjustments = () => {
    if (preview) preview.style.filter = imageFilter();
    adjustmentInputs.forEach(control => {
      imageAdjustments[control.dataset.imageAdjustment] = Number(control.value);
      const output = document.querySelector(`[data-adjustment-value="${control.dataset.imageAdjustment}"]`);
      if (output) output.textContent = `${control.value}%`;
    });
    if (preview) preview.style.filter = imageFilter();
  };
  const resetImageAdjustments = () => {
    adjustmentInputs.forEach(control => { control.value = 100; });
    Object.keys(imageAdjustments).forEach(key => { imageAdjustments[key] = 100; });
    applyImageAdjustments();
  };
  adjustmentInputs.forEach(control => control.addEventListener('input', applyImageAdjustments));
  adjustmentReset?.addEventListener('click', resetImageAdjustments);
  const setAdjustmentAvailability = enabled => {
    adjustmentInputs.forEach(control => { control.disabled = !enabled; });
    if (adjustmentReset) adjustmentReset.disabled = !enabled;
  };
  const clearUpload = () => {
    if (input) input.value = '';
    if (preview) { preview.removeAttribute('src'); preview.style.removeProperty('filter'); }
    resetImageAdjustments();
    setAdjustmentAvailability(false);
    previewPanel?.classList.add('d-none');
    zone?.classList.remove('has-image');
    if (uploadError) uploadError.textContent = '';
  };
  const showPreview = file => {
    if (!file || !profileStorageKey) return;
    const validTypes = ['image/jpeg', 'image/png', 'image/webp'];
    if (!validTypes.includes(file.type)) {
      clearUpload();
      if (uploadError) { uploadError.className = 'small mt-2 text-danger'; uploadError.textContent = 'Choose a JPG, PNG, or WEBP image.'; }
      return;
    }
    if (file.size > (Number(document.getElementById('detectForm')?.dataset?.maxUploadBytes) || 10 * 1024 * 1024)) {
      clearUpload();
      if (uploadError) { uploadError.className = 'small mt-2 text-danger'; uploadError.textContent = (window.VedantaI18n?.t('Choose an image no larger than %(limit)s MB.', {limit:(Number(document.getElementById('detectForm')?.dataset?.maxUploadBytes) || 10 * 1024 * 1024)/1024/1024}) || 'The image exceeds the upload limit.'); }
      return;
    }
    const reader = new FileReader();
    reader.onerror = () => { if (uploadError) { uploadError.className = 'small mt-2 text-danger'; uploadError.textContent = 'This image could not be opened. Try another image.'; } };
    reader.onload = event => {
      preview.src = event.target.result;
      resetImageAdjustments();
      setAdjustmentAvailability(true);
      previewPanel?.classList.remove('d-none');
      zone?.classList.add('has-image');
      if (fileName) fileName.textContent = file.name;
      if (uploadError) { uploadError.className = 'small mt-2 text-success'; uploadError.textContent = 'Image ready for analysis.'; }
    };
    reader.readAsDataURL(file);
  };
  if (input && preview) input.addEventListener('change', () => showPreview(input.files?.[0]));
  document.querySelector('[data-clear-upload]')?.addEventListener('click', clearUpload);
  if (zone && input) {
    ['dragenter', 'dragover'].forEach(name => zone.addEventListener(name, event => { event.preventDefault(); zone.classList.add('dragover'); }));
    ['dragleave', 'drop'].forEach(name => zone.addEventListener(name, event => { event.preventDefault(); zone.classList.remove('dragover'); }));
    zone.addEventListener('drop', event => {
      const file = event.dataTransfer?.files?.[0];
      if (!file) return;
      try { const transfer = new DataTransfer(); transfer.items.add(file); input.files = transfer.files; } catch (_) {}
      showPreview(file);
    });
  }

  document.querySelectorAll('[data-scan]').forEach(button => button.addEventListener('click', () => {
    if (input && !input.files.length) { input.click(); return; }
    const panel = document.querySelector('#scanPanel');
    const result = document.querySelector('#detectionResult');
    if (!panel) return;
    const scanImage = panel.querySelector('[data-scan-image]');
    if (scanImage && preview?.src) { scanImage.src = preview.src; scanImage.style.filter = imageFilter(); }
    panel.classList.remove('d-none');
    result?.classList.add('d-none');
    panel.scrollIntoView({ behavior: 'smooth', block: 'center' });
    const label = panel.querySelector('[data-scan-text]');
    const messages = ['Preparing image\u2026', 'Checking visible symptoms\u2026', 'Matching disease patterns\u2026'];
    let index = 0;
    label.textContent = messages[0];
    const timer = setInterval(() => { index += 1; if (index < messages.length) label.textContent = messages[index]; }, 850);
    setTimeout(() => {
      clearInterval(timer);
      panel.classList.add('d-none');
      result?.classList.remove('d-none');
      result?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, 2800);
  }));

  const videoSearch = document.querySelector('[data-video-search]');
  const videoCards = [...document.querySelectorAll('[data-video-card]')];
  const videoEmpty = document.querySelector('[data-video-empty]');
  let activeCategory = 'all';
  const filterVideos = () => {
    const query = (videoSearch?.value || '').toLowerCase().trim();
    let visible = 0;
    videoCards.forEach(card => {
      const matchesText = card.textContent.toLowerCase().includes(query);
      const matchesCategory = activeCategory === 'all' || card.dataset.category === activeCategory;
      const show = matchesText && matchesCategory;
      card.classList.toggle('d-none', !show);
      if (show) visible += 1;
    });
    videoEmpty?.classList.toggle('d-none', visible !== 0);
  };
  videoSearch?.addEventListener('input', filterVideos);
  const queryFromUrl = new URLSearchParams(window.location.search).get('q');
  if (videoSearch && queryFromUrl) { videoSearch.value = queryFromUrl; filterVideos(); }
  document.querySelectorAll('[data-video-filter]').forEach(button => button.addEventListener('click', () => {
    activeCategory = button.dataset.videoFilter;
    document.querySelectorAll('[data-video-filter]').forEach(item => { item.classList.toggle('btn-vedanta', item === button); item.classList.toggle('btn-light', item !== button); item.classList.toggle('active', item === button); });
    filterVideos();
  }));
  videoSearch?.addEventListener('keydown', event => { if (event.key === 'Enter') { event.preventDefault(); document.querySelector('[data-youtube-search]')?.click(); } });

  document.querySelectorAll('[data-library-search]').forEach(search => search.addEventListener('input', () => {
    const query = search.value.toLowerCase();
    document.querySelectorAll('[data-disease-card]').forEach(card => card.classList.toggle('d-none', !card.textContent.toLowerCase().includes(query)));
  }));
  document.querySelectorAll('[data-view]').forEach(button => button.addEventListener('click', () => {
    document.querySelectorAll('[data-view-panel]').forEach(panel => panel.classList.toggle('d-none', panel.dataset.viewPanel !== button.dataset.view));
  }));

  const updateAdminTableCount = table => {
    if (!table) return;
    const visible = [...table.querySelectorAll('tbody tr')].filter(row => !row.classList.contains('d-none')).length;
    const count = document.querySelector(`[data-table-count="${table.id}"]`);
    if (count) count.textContent = `${visible} record${visible === 1 ? '' : 's'}`;
  };
  const updateAdminRowVisibility = row => {
    const hidden = ['searchHidden', 'selectHidden', 'dateHidden'].some(key => row.dataset[key] === 'true');
    row.classList.toggle('d-none', hidden);
  };
  document.querySelectorAll('[data-admin-table-search]').forEach(input => input.addEventListener('input', () => {
    const table = document.getElementById(input.dataset.adminTableSearch);
    const query = input.value.toLowerCase().trim();
    table?.querySelectorAll('tbody tr').forEach(row => {
      row.dataset.searchHidden = String(!row.textContent.toLowerCase().includes(query));
      updateAdminRowVisibility(row);
    });
    updateAdminTableCount(table);
  }));
  document.querySelectorAll('[data-admin-select-filter]').forEach(select => select.addEventListener('change', () => {
    const table = document.getElementById(select.dataset.adminSelectFilter);
    const headers = [...(table?.querySelectorAll('thead th') || [])];
    const columnIndex = headers.findIndex(header => header.textContent.replace(/\s+/g, ' ').trim() === select.dataset.filterLabel);
    const value = select.value.toLowerCase();
    table?.querySelectorAll('tbody tr').forEach(row => {
      const cell = row.children[columnIndex];
      const cellValue = (cell?.querySelector('select option:checked')?.textContent || cell?.textContent || '').replace(/\s+/g, ' ').trim().toLowerCase();
      row.dataset.selectHidden = String(Boolean(value) && cellValue !== value);
      updateAdminRowVisibility(row);
    });
    updateAdminTableCount(table);
  }));
  document.querySelectorAll('[data-table-count]').forEach(count => updateAdminTableCount(document.getElementById(count.dataset.tableCount)));
  document.querySelectorAll('[data-print]').forEach(button => button.addEventListener('click', () => window.print()));

  const reportStatusStorageKey = 'vedanta-report-statuses';
  let reportStatuses = {};
  try { reportStatuses = JSON.parse(localStorage.getItem(reportStatusStorageKey) || '{}'); } catch (_) {}
  document.querySelectorAll('[data-report-status]').forEach(select => {
    const reportId = select.closest('[data-report-id]')?.dataset.reportId;
    if (!reportId) return;
    if (reportStatuses[reportId]) select.value = reportStatuses[reportId];
    select.addEventListener('change', () => {
      reportStatuses[reportId] = select.value;
      try { localStorage.setItem(reportStatusStorageKey, JSON.stringify(reportStatuses)); } catch (_) {}
      const statusLabel = select.options[select.selectedIndex].text;
      const message = document.querySelector('[data-report-status-message]');
      if (message) message.textContent = `${reportId} status changed to ${statusLabel}.`;
      const toastElement = document.querySelector('#reportStatusToast');
      if (toastElement && window.bootstrap?.Toast) window.bootstrap.Toast.getOrCreateInstance(toastElement).show();
    });
  });
  const feedbackStatusStorageKey = 'vedanta-feedback-statuses';
  let feedbackStatuses = {};
  try { feedbackStatuses = JSON.parse(localStorage.getItem(feedbackStatusStorageKey) || '{}'); } catch (_) {}
  document.querySelectorAll('[data-feedback-status]').forEach(select => {
    const feedbackId = select.closest('[data-feedback-id]')?.dataset.feedbackId;
    if (!feedbackId) return;
    if (feedbackStatuses[feedbackId]) select.value = feedbackStatuses[feedbackId];
    select.addEventListener('change', () => {
      feedbackStatuses[feedbackId] = select.value;
      try { localStorage.setItem(feedbackStatusStorageKey, JSON.stringify(feedbackStatuses)); } catch (_) {}
      const statusLabel = select.options[select.selectedIndex].text;
      const message = document.querySelector('[data-feedback-status-message]');
      if (message) message.textContent = `${feedbackId} status changed to ${statusLabel}.`;
      const toastElement = document.querySelector('#feedbackStatusToast');
      if (toastElement && window.bootstrap?.Toast) window.bootstrap.Toast.getOrCreateInstance(toastElement).show();
    });
  });
  const applyDateVisibility = (item, matchesDate) => {
    item.dataset.dateHidden = matchesDate ? 'false' : 'true';
    if (item.matches('tr')) updateAdminRowVisibility(item);
    else item.classList.toggle('d-none', !matchesDate);
  };
  document.querySelectorAll('[data-date-filter]').forEach(filter => {
    filter.querySelector('[data-apply-date-filter]')?.addEventListener('click', () => {
      const from = filter.querySelector('[data-date-from]')?.value || '';
      const to = filter.querySelector('[data-date-to]')?.value || '';
      const target = filter.dataset.dateTarget;
      const items = [...(document.getElementById(target)?.querySelectorAll('tbody tr') || [])];
      let visible = 0;
      items.forEach(item => {
        const date = item.dataset.recordDate || '';
        const matches = Boolean(date) && (!from || date >= from) && (!to || date <= to);
        applyDateVisibility(item, matches);
        if (matches && item.dataset.selectHidden !== 'true') visible += 1;
      });
      const status = filter.querySelector('[data-date-filter-status]');
      if (status) {
        status.classList.remove('d-none');
        const message = from || to ? '%(count)s records found for the selected dates.' : '%(count)s records found.';
        status.textContent = window.VedantaI18n?.t(message, {count:visible}) || message.replace('%(count)s',visible);
      }
      updateAdminTableCount(document.getElementById(target));
    });
  });
  const normalizeExportText = value => value.replace(/\s+/g, ' ').trim();
  const asciiPdfText = value => value.normalize('NFKD').replace(/[^\x20-\x7E]/g, '').replace(/\\/g, '\\\\').replace(/\(/g, '\\(').replace(/\)/g, '\\)');
  const wrapPdfLine = (value, width = 105) => {
    const words = normalizeExportText(value).split(' ');
    const lines = [];
    let line = '';
    words.forEach(word => {
      if ((line + ' ' + word).trim().length > width && line) { lines.push(line); line = word; }
      else line = (line + ' ' + word).trim();
    });
    if (line) lines.push(line);
    return lines;
  };
  const downloadTextPdf = (title, sourceLines) => {
    const exportDate = new Date();
    const dateLabel = exportDate.toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' });
    const lines = sourceLines.flatMap(line => wrapPdfLine(line, 105));
    if (!lines.length) lines.push('No records match the applied filters.');
    const pageChunks = [];
    for (let index = 0; index < lines.length; index += 44) pageChunks.push(lines.slice(index, index + 44));
    const objects = [];
    const pageIds = pageChunks.map((_, index) => 5 + index * 2);
    objects[1] = '<< /Type /Catalog /Pages 2 0 R >>';
    objects[2] = `<< /Type /Pages /Kids [${pageIds.map(id => `${id} 0 R`).join(' ')}] /Count ${pageIds.length} >>`;
    objects[3] = '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>';
    objects[4] = '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>';
    pageChunks.forEach((pageLines, index) => {
      const pageId = 5 + index * 2;
      const contentId = pageId + 1;
      const bodyText = pageLines.map(line => `(${asciiPdfText(line)}) Tj T*`).join('\n');
      const stream = [
        '0.153 0.478 0.271 rg 0 770 595 72 re f',
        '1 1 1 rg 38 790 m 46 812 63 811 68 792 c 60 779 46 780 38 790 c f',
        'BT /F2 20 Tf 1 1 1 rg 82 802 Td (Vedanta.ai) Tj ET',
        'BT /F1 9 Tf 0.88 1 0.91 rg 82 785 Td (Plant Disease Detection Platform) Tj ET',
        'q 0.92 0.96 0.93 rg BT /F2 46 Tf 0.707 0.707 -0.707 0.707 145 300 Tm (Vedanta.ai) Tj ET Q',
        `BT /F2 16 Tf 0.153 0.478 0.271 rg 42 735 Td (${asciiPdfText(title)}) Tj ET`,
        `BT /F1 8 Tf 0.35 0.42 0.37 rg 42 718 Td (Generated ${asciiPdfText(dateLabel)}  |  Page ${index + 1} of ${pageChunks.length}) Tj ET`,
        '0.78 0.86 0.8 RG 42 707 m 553 707 l S',
        `BT /F1 9 Tf 0.12 0.16 0.13 rg 42 688 Td 13 TL ${bodyText} ET`,
        '0.78 0.86 0.8 RG 42 45 m 553 45 l S',
        'BT /F1 8 Tf 0.35 0.42 0.37 rg 42 29 Td (Vedanta.ai  |  Confidential administrative export) Tj ET'
      ].join('\n');
      objects[pageId] = `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents ${contentId} 0 R >>`;
      objects[contentId] = `<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`;
    });
    let pdf = '%PDF-1.4\n';
    const offsets = [0];
    for (let id = 1; id < objects.length; id += 1) {
      offsets[id] = pdf.length;
      pdf += `${id} 0 obj\n${objects[id]}\nendobj\n`;
    }
    const xrefOffset = pdf.length;
    pdf += `xref\n0 ${objects.length}\n0000000000 65535 f \n`;
    for (let id = 1; id < objects.length; id += 1) pdf += `${String(offsets[id]).padStart(10, '0')} 00000 n \n`;
    pdf += `trailer\n<< /Size ${objects.length} /Root 1 0 R >>\nstartxref\n${xrefOffset}\n%%EOF`;
    const link = document.createElement('a');
    link.href = URL.createObjectURL(new Blob([pdf], { type: 'application/pdf' }));
    link.download = `vedanta-ai-${title.toLowerCase().replace(/[^a-z0-9]+/g, '-')}-${exportDate.toISOString().slice(0, 10)}.pdf`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  };
  document.querySelectorAll('[data-export-pdf]').forEach(button => button.addEventListener('click', () => {
    const title = button.dataset.pdfTitle || 'Export';
    const target = button.dataset.pdfTarget;
    const table = document.getElementById(target);
    if (!table) return;
    const headers = [...table.querySelectorAll('thead th')];
    const includedIndexes = headers.map((header, index) => ({ index, label: normalizeExportText(header.textContent) }))
      .filter(item => item.label && item.label.toLowerCase() !== 'actions' && item.label.toLowerCase() !== 'details');
    const lines = [includedIndexes.map(item => item.label).join(' | ')];
    [...table.querySelectorAll('tbody tr:not(.d-none)')].filter(row => row.offsetParent !== null).forEach(row => {
      const cells = [...row.children];
      const values = includedIndexes.map(item => {
        const cell = cells[item.index];
        const selected = cell?.querySelector('select option:checked');
        return normalizeExportText(selected?.textContent || cell?.querySelector('img')?.alt || cell?.textContent || '');
      });
      if (values.some(Boolean)) lines.push(values.join(' | '));
    });
    downloadTextPdf(title, lines);
  }));
  const adminSettingsForm = document.querySelector('[data-admin-settings]');
  if (adminSettingsForm) {
    const settingsKey = 'vedanta-admin-settings';
    const stateLabel = adminSettingsForm.querySelector('[data-settings-state]');
    const confidenceRange = adminSettingsForm.querySelector('[data-confidence-range]');
    const confidenceValue = adminSettingsForm.querySelector('[data-confidence-value]');
    const updateConfidence = () => { if (confidenceRange && confidenceValue) confidenceValue.textContent = `${confidenceRange.value}%`; };
    const readSettings = () => Object.fromEntries([...adminSettingsForm.elements]
      .filter(field => field.name)
      .map(field => [field.name, field.type === 'checkbox' ? field.checked : field.value]));
    const applySettings = settings => {
      Object.entries(settings).forEach(([name, value]) => {
        const field = adminSettingsForm.elements.namedItem(name);
        if (!field) return;
        if (field.type === 'checkbox') field.checked = Boolean(value);
        else field.value = value;
      });
      updateConfidence();
    };
    try { applySettings(JSON.parse(localStorage.getItem(settingsKey) || '{}')); } catch (_) { updateConfidence(); }
    adminSettingsForm.addEventListener('input', () => {
      updateConfidence();
      if (stateLabel) { stateLabel.textContent = 'Unsaved changes'; stateLabel.className = 'small text-warning d-block'; }
    });
    adminSettingsForm.addEventListener('submit', event => {
      event.preventDefault();
      if (!adminSettingsForm.checkValidity()) { adminSettingsForm.reportValidity(); return; }
      try { localStorage.setItem(settingsKey, JSON.stringify(readSettings())); } catch (_) {}
      if (stateLabel) { stateLabel.textContent = 'All changes saved'; stateLabel.className = 'small text-success d-block'; }
      const toastElement = document.querySelector('#settingsSavedToast');
      if (toastElement && window.bootstrap?.Toast) window.bootstrap.Toast.getOrCreateInstance(toastElement).show();
    });
    adminSettingsForm.querySelector('[data-settings-reset]')?.addEventListener('click', () => {
      adminSettingsForm.reset();
      try { localStorage.removeItem(settingsKey); } catch (_) {}
      updateConfidence();
      if (stateLabel) { stateLabel.textContent = 'Defaults restored'; stateLabel.className = 'small text-secondary d-block'; }
    });
  }
  document.querySelector('[data-delete-account-form]')?.addEventListener('submit', () => {
    try { const key = document.body?.dataset.profileStorageKey; if (key) localStorage.removeItem(key); } catch (_) {}
  });
  document.querySelector('[data-delete-information-form]')?.addEventListener('submit', () => {
    try { const key = document.body?.dataset.profileStorageKey; if (key) localStorage.removeItem(key); } catch (_) {}
  });
  const profilePhotoInput = document.querySelector('[data-profile-photo]');
  const profilePhotoPreview = document.querySelector('[data-profile-preview]');
  const profilePhotoStatus = document.querySelector('[data-profile-photo-status]');
  const profileStorageKey = document.body?.dataset.profileStorageKey || null;
  const updateVisibleAvatars = source => {
    if (profilePhotoPreview) profilePhotoPreview.src = source;
    document.querySelectorAll('.profile-hover .avatar, .user-menu img, .profile-dropdown-head img').forEach(image => { image.src = source; });
  };
  try {
    localStorage.removeItem('vedanta-user-profile-photo');
    localStorage.removeItem('vedanta-admin-profile-photo');
    const savedProfilePhoto = profileStorageKey ? localStorage.getItem(profileStorageKey) : null;
    if (savedProfilePhoto) updateVisibleAvatars(savedProfilePhoto);
  } catch (_) {}
  profilePhotoInput?.addEventListener('change', () => {
    const file = profilePhotoInput.files?.[0];
    if (!file || !profileStorageKey) return;
    const validTypes = ['image/jpeg', 'image/png', 'image/webp'];
    if (!validTypes.includes(file.type)) {
      profilePhotoInput.value = '';
      if (profilePhotoStatus) { profilePhotoStatus.className = 'profile-photo-status small mt-2 text-danger'; profilePhotoStatus.textContent = 'Choose a JPG, PNG, or WEBP image.'; }
      return;
    }
    if (file.size > 2 * 1024 * 1024) {
      profilePhotoInput.value = '';
      if (profilePhotoStatus) { profilePhotoStatus.className = 'profile-photo-status small mt-2 text-danger'; profilePhotoStatus.textContent = 'The image must be smaller than 2 MB.'; }
      return;
    }
    const reader = new FileReader();
    reader.addEventListener('error', () => { if (profilePhotoStatus) { profilePhotoStatus.className = 'profile-photo-status small mt-2 text-danger'; profilePhotoStatus.textContent = 'The image could not be read. Try another file.'; } });
    reader.addEventListener('load', () => {
      try { localStorage.setItem(profileStorageKey, reader.result); } catch (_) {
        if (profilePhotoStatus) { profilePhotoStatus.className = 'profile-photo-status small mt-2 text-warning'; profilePhotoStatus.textContent = 'Preview updated, but this browser could not save the image.'; }
        updateVisibleAvatars(reader.result);
        return;
        
      }
      updateVisibleAvatars(reader.result);
      if (profilePhotoStatus) { profilePhotoStatus.className = 'profile-photo-status small mt-2 text-success'; profilePhotoStatus.textContent = 'Profile photo updated successfully.'; }
    });
    reader.readAsDataURL(file);
  });
});


















