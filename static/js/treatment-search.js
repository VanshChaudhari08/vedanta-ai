(function () {
  'use strict';
  const ui = text => window.VedantaI18n?.t(text) || text;
  const normalize = value => value.normalize('NFKC').toLowerCase().replace(/[_-]/g,' ').replace(/\s+/g,' ').trim();
  const escape = value => value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  function suggestions(value, vocabulary) {
    const query = normalize(value);
    if (!query) return [];
    const tokens = query.split(' ').filter(t => query === t || !['plant','plants','disease','diseases','leaf','leaves','for','of','to'].includes(t));
    if (!tokens.length) return [];
    const candidates = new Set();
    for (const crop of vocabulary.crops) {
      const name = crop.name;
      const inferred = crop.aliases.some(alias => query === normalize(alias) || query.startsWith(normalize(alias) + ' '));
      let aliases = [name];
      if (inferred) {
        const alias = [...crop.aliases].sort((a,b)=>b.length-a.length).find(a=>query===normalize(a) || query.startsWith(normalize(a)+' '));
        aliases = [name, alias];
      }
      for (const label of new Set(aliases)) {
        candidates.add(`${label} leaf diseases`);
        if (crop.diseases.some(d=>d.includes('blight'))) candidates.add(`${label} blight disease`);
        for (const disease of crop.diseases) candidates.add(`${label} ${disease} treatment`);
        if (crop.diseases.some(d=>d.includes('leaf spot'))) candidates.add(`${label} leaf spot disease`);
        candidates.add(`${label} organic disease management`);
        candidates.add(`${label} disease prevention`);
        for (const disease of crop.diseases) {
          for (const suffix of ['symptoms','organic treatment','prevention']) candidates.add(`${label} ${disease} ${suffix}`);
        }
        if (inferred) {
          for (const disease of vocabulary.diseases) {
            if (!crop.diseases.some(d=>d.includes(disease)) && !crop.diseases.includes(disease)) continue;
            const canonical = normalize(disease);
            if (query.includes(canonical)) {
              for (const suffix of ['treatment','leaf symptoms','organic treatment','disease prevention']) candidates.add(`${label} ${disease} ${suffix}`);
            }
          }
        }
      }
    }
    for (const disease of vocabulary.diseases) {
      for (const topic of vocabulary.topics) candidates.add(`${disease.charAt(0).toUpperCase()+disease.slice(1)} ${topic}`);
    }
    // Regional names are data aliases, not an official YouTube suggestion service.
    for (const [disease,aliases] of Object.entries(vocabulary.diseaseAliases || {})) {
      for (const alias of aliases) {
        if (!query.includes(normalize(alias))) continue;
        for (const crop of vocabulary.crops) {
          const cropAlias = crop.aliases.find(a => query.startsWith(normalize(a)+' '));
          if (cropAlias && crop.diseases.some(d=>d.includes(disease))) {
            candidates.add(`${cropAlias} ${alias}`);
          }
        }
      }
    }
    const seen = new Set();
    return [...candidates].filter(candidate=> {
      const text = normalize(candidate);
      if (seen.has(text) || text === query) return false;
      if (!tokens.every(t => text.split(' ').some(word=>word.startsWith(t)))) return false;
      seen.add(text); return true;
    }).map((text,index)=>({text,index,score:(normalize(text).startsWith(query) ? 30 : 0) + (normalize(text).includes(query) ? 10 : 0)}))
      .sort((a,b)=>b.score-a.score || a.index-b.index).slice(0,8).map(item=>item.text);
  }
  function attach({section, form, input, search, invalidate}) {
    const list = section.querySelector('[data-youtube-suggestions]');
    const clear = section.querySelector('[data-youtube-clear]');
    const source = document.getElementById('videoSearchVocabulary');
    if (!list || !source) return false;
    const vocabulary = JSON.parse(source.textContent);
    const delay = Number(section.dataset.debounceMs) || 500;
    const minimum = Number(section.dataset.minQueryLength) || 3;
    let timer = null, active = -1, options = [], composing = false;
    function close() {
      list.hidden = true; active = -1;
      input.setAttribute('aria-expanded','false'); input.removeAttribute('aria-activedescendant');
    }
    function choose(value) {
      window.clearTimeout(timer); input.value = value; invalidate(); close();
      clear.hidden = false; input.focus(); close(); search();
    }
    function update() {
      list.replaceChildren(); options = suggestions(input.value,vocabulary); active = -1;
      input.removeAttribute('aria-activedescendant');
      const tokens = normalize(input.value).split(' ').filter(Boolean).sort((a,b)=>b.length-a.length);
      const pattern = tokens.length ? new RegExp(tokens.map(escape).join('|'),'gi') : null;
      options.forEach((value,index)=> {
        const option = document.createElement('button');
        option.type='button'; option.className='youtube-suggestion'; option.id=`videoSuggestion${index}`;
        option.setAttribute('role','option'); option.setAttribute('aria-selected','false'); option.tabIndex=-1;
        let previous = 0;
        if (pattern) {
          for (const match of value.matchAll(pattern)) {
            option.append(document.createTextNode(value.slice(previous,match.index)));
            const mark = document.createElement('mark');mark.textContent=match[0];option.append(mark);
            previous=match.index+match[0].length;
          }
        }
        option.append(document.createTextNode(value.slice(previous)));
        option.addEventListener('pointerdown',event=>event.preventDefault());
        option.addEventListener('click',()=>choose(value));list.append(option);
      });
      list.hidden = !options.length;input.setAttribute('aria-expanded',String(Boolean(options.length)));
    }
    function changed() {
      window.clearTimeout(timer); invalidate(); clear.hidden = !input.value;
      if (composing) {close();return;}
      update();
      const text = normalize(input.value);
      if (!text || text.length >= minimum) timer = window.setTimeout(()=>search(),delay);
      else section.querySelector('[data-youtube-status]').textContent = ui('Keep typing or select a suggestion.');
    }
    input.addEventListener('input',changed);
    input.addEventListener('compositionstart',()=> {composing=true;window.clearTimeout(timer);invalidate();close();});
    input.addEventListener('compositionend',()=> {composing=false;changed();});
    input.addEventListener('focus',update);
    input.addEventListener('keydown',event=> {
      if (composing || event.isComposing) return;
      if (event.key==='Escape') {close();return;}
      if (event.key==='Tab') {close();return;}
      if (event.key==='ArrowDown' || event.key==='ArrowUp') {
        if (!options.length || list.hidden) update();
        if (!options.length) return;
        event.preventDefault();
        active = (active + (event.key==='ArrowDown' ? 1 : active < 0 ? 0 : -1) + options.length) % options.length;
        [...list.children].forEach((option,index)=>option.setAttribute('aria-selected',String(index===active)));
        const selected=list.children[active];input.setAttribute('aria-activedescendant',selected.id);
        selected.scrollIntoView({block:'nearest'});
      } else if (event.key==='Enter') {
        window.clearTimeout(timer);
        if (!list.hidden && active>=0) {event.preventDefault();choose(options[active]);}
        else close();
      }
    });
    form.addEventListener('submit',()=> {window.clearTimeout(timer);close();});
    document.addEventListener('pointerdown',event=> {if (!form.contains(event.target)) close();});
    clear.addEventListener('click',()=> {input.value='';window.clearTimeout(timer);invalidate();close();clear.hidden=true;input.focus();search();});
    window.addEventListener('pagehide',()=>window.clearTimeout(timer));
    clear.hidden = !input.value;
    return true;
  }
  window.VedantaTreatmentSearch = {suggestions,attach};
})();
