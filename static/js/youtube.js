(function () {
  'use strict';
  const ui = (text,values) => window.VedantaI18n?.t(text,values) || (values ? text.replace(/%\((\w+)\)s/g,(match,name)=>values[name] ?? match) : text);
  let current = null;
  const responseCache = new Map();
  const messages = {
    not_configured: 'YouTube recommendations are not configured on this server.',
    quota_exceeded: 'The YouTube search quota has been reached. Recommendations will be available after it resets.',
    invalid_credentials: 'YouTube recommendations could not authenticate with Google. Check the server API key.',
    api_disabled: 'The YouTube Data API is disabled for the server project.',
    access_denied: 'Google denied this server access to the YouTube Data API.',
    network_timeout: 'The YouTube service did not respond. Check the server network and try again.',
    service_unavailable: 'The YouTube service is temporarily unavailable. Try again shortly.',
    rate_limited: 'Too many video requests. Please wait a minute before retrying.',
    invalid_prediction: 'A specific crop and predicted condition are needed to find relevant videos.'
  };
  function element(tag, classes, text) {
    const node = document.createElement(tag);
    node.className = classes;
    if (text) node.textContent = text;
    return node;
  }
  function duration(value) {
    const match = /^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$/.exec(value || '');
    return match ? [match[1] && `${match[1]}h`, match[2] && `${match[2]}m`, match[3] && `${match[3]}s`].filter(Boolean).join(' ') : '';
  }
  function render(section, data) {
    const container = section.querySelector('[data-youtube-results]');
    container.replaceChildren();
    const groups = new Map();
    for (const video of data.videos) {
      let category = data.feed === 'latest' ? 'Latest Plant Disease Videos' : video.category;
      // Identification first for all unconfirmed predictions, with no duplicated cards.
      if (data.feed !== 'latest' && data.recommendationFocus !== 'treatment' && video.categories.includes('Disease Identification & Symptoms')) category = 'Disease Identification & Symptoms';
      if (data.recommendationFocus === 'treatment' && video.treatmentRelevant) {
        category = video.categories.find(c => ['Organic Treatment','Chemical Treatment','Treatment & Disease Management','Prevention & Best Practices'].includes(c)) || 'Treatment & Disease Management';
      }
      if (!groups.has(category)) groups.set(category, []);
      groups.get(category).push(video);
    }
    const treatmentGroups = ['Organic Treatment','Chemical Treatment','Treatment & Disease Management','Prevention & Best Practices'];
    const ordered = [...groups.keys()].sort((a,b) => data.recommendationFocus === 'treatment' ?
      (treatmentGroups.includes(a) ? treatmentGroups.indexOf(a) : 99) - (treatmentGroups.includes(b) ? treatmentGroups.indexOf(b) : 99) :
      (a.startsWith('Disease Identification') ? -1 : b.startsWith('Disease Identification') ? 1 : 0));
    for (const category of ordered) {
      container.append(element('h3','h6 fw-bold mt-3 mb-3',ui(category)));
      const grid = element('div','youtube-grid mb-4');
      for (const video of groups.get(category)) {
        if (!/^[A-Za-z0-9_-]{11}$/.test(video.videoId)) continue;
        const card = element('article','youtube-card card h-100');
        const img = element('img','card-img-top');
        const thumbnail = new URL(video.thumbnail);
        if (thumbnail.protocol !== 'https:' || !['i.ytimg.com','img.youtube.com'].includes(thumbnail.hostname)) continue;
        img.src = thumbnail.href; img.alt = ''; img.loading = 'lazy'; img.referrerPolicy = 'no-referrer';
        card.append(img);
        const body = element('div','card-body d-flex flex-column');
        body.append(element('h4','h6 fw-bold',video.title));
        body.append(element('p','small text-secondary mb-2',video.channelTitle));
        const date = new Date(video.publishedAt);
        const meta = [!Number.isNaN(date.valueOf()) && date.toLocaleDateString(), duration(video.duration), video.language === 'unknown' ? ui('Language not specified') : `Language: ${video.language}`].filter(Boolean);
        body.append(element('p','small text-muted',meta.join(' · ')));
        const link = element('a','btn btn-outline-secondary mt-auto',ui('Watch on YouTube'));
        link.href = 'https://www.youtube.com/watch?v=' + video.videoId;
        link.target = '_blank'; link.rel = 'noopener noreferrer';
        body.append(link); card.append(body); grid.append(card);
      }
      container.append(grid);
    }
  }
  async function load(section, job, attempt = 0) {
    if (current !== job || !section.isConnected) return;
    const status = section.querySelector('[data-youtube-status]');
    const retry = section.querySelector('[data-youtube-retry]');
    const browse = section.querySelector('[data-youtube-browse]');
    browse?.classList.add('d-none');
    section.dataset.exportLoading = 'true';
    retry?.classList.add('d-none');
    if (section.dataset.inlineRecommendations !== 'true' || !section.querySelector('[data-youtube-results]').children.length) {
      status.textContent = ui('Finding related videos...');
    }
    try {
      const language = (document.documentElement.lang || 'en').split('-')[0];
      const selectedLanguage = ['en','hi','gu'].includes(language) ? language : 'en';
      const params = new URLSearchParams(job.feed === 'latest' ? {feed:'latest',language:selectedLanguage} : job.search !== undefined ?
        {q:job.search, crop:job.crop || '', language:selectedLanguage} :
        {disease:section.dataset.disease || '', language:selectedLanguage});
      if (job.search === undefined && !job.feed) {
        const requestedCrop = (section.dataset.crop || '').trim();
        if (requestedCrop && !['crop','general crop','unknown','unknown crop','plant','none'].includes(requestedCrop.toLowerCase())) params.set('crop', requestedCrop);
        if (section.dataset.scientificName) params.set('scientific_name', section.dataset.scientificName);
      }
      if (job.refresh && job.search === undefined && !job.feed) params.set('refresh','1');
      const live = section.dataset.liveSearch === 'true' && !job.feed && job.search !== undefined;
      const url = (live ? '/api/youtube/search?' : '/api/youtube/recommendations?') + params;
      job.cacheKey = url;
      const memo = responseCache.get(url);
      let response, data;
      if (memo && memo.expires > Date.now()) {
        response = {ok:true,status:200}; data = memo.data;
      } else {
        response = await fetch(url, {signal:job.controller.signal, credentials:'same-origin'});
        data = await response.json();
        if (response.ok && response.status !== 202 && !data.incomplete) {
          if (responseCache.size >= 100) responseCache.delete(responseCache.keys().next().value);
          responseCache.set(url,{data,expires:Date.now()+(data.videos?.length ? (job.feed ? 3600000 : 86400000) : 300000)});
        }
      }
      if (current !== job || !section.isConnected) return;
      if (response.status === 202 && attempt < 20) {
        job.timer = window.setTimeout(() => load(section, job, attempt + 1), 1500);
        return;
      }
      if (!response.ok || response.status === 202) {
        const failure = new Error(data.error || 'service_unavailable');
        failure.detail = data.message;
        throw failure;
      }
      section.dataset.exportToken = data.exportToken || '';
      section.dataset.exportLoading = 'false';
      render(section, data);
      if (live && data.incomplete) { status.textContent = ui('Keep typing or select a plant or disease suggestion.'); return; }
      if (section.dataset.inlineRecommendations === 'true' && !data.videos.length) {
        status.textContent = ui('No relevant videos were found for this condition.');
        return;
      }
      if (!data.videos.length) {
        retry?.classList.remove('d-none');
        if (browse) {
          browse.href = 'https://www.youtube.com/results?search_query=' + encodeURIComponent([data.crop || section.dataset.crop || '', data.disease || section.dataset.disease || ''].join(' ').trim());
          browse.classList.remove('d-none');
        }
      }
      if (data.videos.length && data.matchScope === 'general_care') {
        status.textContent = ui('General healthy-plant care videos; the crop was not identified.');
        return;
      }
      if (data.videos.length && data.matchScope === 'general_condition') {
        status.textContent = ui('General %(disease)s videos; crop was not identified.',{disease:data.disease});
        return;
      }
      if (data.videos.length && data.matchScope === 'crop_management') {
        status.textContent = ui('General %(crop)s disease-management videos; these are not specific to %(disease)s.',{crop:data.crop,disease:data.disease});
        return;
      }
      if (data.videos.length && data.matchScope === 'broader_condition') {
        status.textContent = ui('Related %(topic)s videos for %(crop)s; no exact video match for %(disease)s.',{topic:data.matchedDisease,crop:data.crop,disease:data.disease});
        return;
      }
      if (live && !data.videos.length) { status.textContent = ui('No relevant treatment videos found. Try another plant or disease name.'); return; }
      if (data.videos.length && data.recommendationFocus === 'treatment' && data.treatmentVideoCount === 0) {
        status.textContent = ui('No treatment-specific matches found. Related condition videos are shown.');
        return;
      }
      status.textContent = data.videos.length ? (data.fallbackLanguage ? 'English search fallback used; spoken language may vary.' : '') : 'No matching videos found for this condition.';
    } catch (error) {
      section.dataset.exportLoading = 'false';
      if (error.name === 'AbortError' || current !== job || !section.isConnected) return;
      if (section.dataset.inlineRecommendations === 'true') {
        status.textContent = section.querySelector('[data-youtube-results]').children.length ? (status.textContent || 'Showing saved video recommendations.') : error.detail || messages[error.message] || 'Video recommendations are temporarily unavailable.';
        return;
      }
      status.textContent = section.dataset.liveSearch === 'true' && error.message !== 'invalid_prediction' ? ui('Unable to load YouTube videos right now. Please try again.') : (error.message === 'invalid_prediction' && error.detail) || messages[error.message] || 'YouTube videos could not be loaded. Please try again.';
      if (section.dataset.liveSearch === 'true' || !['invalid_prediction','not_configured','invalid_credentials','api_disabled'].includes(error.message)) retry?.classList.remove('d-none');
    }
  }
  function start() {
    const section = document.querySelector('[data-youtube-section]');
    if (current && current.section === section) return;
    if (current) { current.controller.abort(); window.clearTimeout(current.timer); }
    current = null;
    if (!section) return;
    const job = {section, controller:new AbortController()};
    current = job;
    if (section.dataset.inlineRecommendations === 'true') {
      const crop = (section.dataset.crop || '').trim();
      const disease = (section.dataset.disease || '').trim();
      if (!disease) {
        section.querySelector('[data-youtube-status]').textContent = ui('The predicted condition is missing, so recommendations cannot be searched.');
        return;
      }
    }
    section.querySelector('[data-youtube-retry]')?.addEventListener('click', () => {
      if (current?.cacheKey) responseCache.delete(current.cacheKey);
      if (current) current.refresh = true;
      load(section,current);
    });
    const cropSelect = section.querySelector('[data-youtube-crop-select]');
    cropSelect?.addEventListener('change', () => {
      if (current) { current.controller.abort(); window.clearTimeout(current.timer); }
      section.dataset.crop = cropSelect.value;
      section.querySelector('[data-youtube-results]').replaceChildren();
      current = {section, controller:new AbortController()};
      load(section,current);
    });
    const form = section.querySelector('[data-youtube-form]');
    if (form) {
      const input = form.elements.namedItem('q');
      const crop = form.elements.namedItem('crop');
      function search() {
        if (current) { current.controller.abort(); window.clearTimeout(current.timer); }
        const next = {section, controller:new AbortController(), search:section.dataset.liveSearch === 'true' ? input.value.normalize('NFKC').toLowerCase().replace(/\s+/g,' ').trim() : input.value.trim(), crop:crop?.value || ''};
        current = next;
        section.querySelector('[data-youtube-results]').replaceChildren();
        if (!next.search && section.dataset.defaultFeed === 'latest') {
          next.feed = 'latest';
          load(section,next);
          return;
        }
        if (!next.search) {
          section.querySelector('[data-youtube-status]').textContent = 'Enter a crop and condition to search.';
          section.querySelector('[data-youtube-retry]')?.classList.add('d-none');
          return;
        }
        load(section,next);
      }
      form.addEventListener('submit', event => { event.preventDefault(); search(); });
      function invalidate() {
        if (current) { current.controller.abort(); window.clearTimeout(current.timer); }
        current = {section, controller:new AbortController()};
        section.querySelector('[data-youtube-results]').replaceChildren();
        section.querySelector('[data-youtube-retry]')?.classList.add('d-none');
        section.querySelector('[data-youtube-status]').textContent = section.dataset.liveSearch === 'true' ? 'Finding matching videos...' : 'Press Search to find videos.';
      }
      input.value = section.dataset.initialQuery || '';
      if (crop) crop.value = section.dataset.initialCrop || '';
      if (section.dataset.liveSearch !== 'true' || !window.VedantaTreatmentSearch?.attach({section,form,input,search,invalidate})) {
        input.addEventListener('input', invalidate);
      }
      crop?.addEventListener('change', invalidate);
      if (input.value || section.dataset.defaultFeed === 'latest') search();
      return;
    }
    load(section,job);
  }
  const content = document.getElementById('resultContent');
  if (content) new MutationObserver(start).observe(content, {childList:true});
  window.addEventListener('pagehide', () => { if (current) { current.controller.abort(); window.clearTimeout(current.timer); } });
  start();
})();
