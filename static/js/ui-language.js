(function () {
  'use strict';
  const source=document.getElementById('uiTranslations');
  let catalog={};
  try { catalog=source ? JSON.parse(source.textContent) : {}; } catch (_) { /* English fallback. */ }
  window.VedantaI18n={t(text,values) {
    const key=String(text ?? '').replace(/\s+/g,' ').trim();
    const translated=Object.prototype.hasOwnProperty.call(catalog,key) ? catalog[key] : text;
    return values ? String(translated).replace(/%\((\w+)\)s/g,(match,name)=>Object.prototype.hasOwnProperty.call(values,name) ? String(values[name]) : match) : translated;
  }};
})();
