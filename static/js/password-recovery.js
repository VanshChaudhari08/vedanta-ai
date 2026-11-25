/* Recovery state lives in the HttpOnly server session, never browser storage. */
(function () {
  'use strict';
  const ui = text => window.VedantaI18n?.t(text) || text;
  const forms = Array.from(document.querySelectorAll('[data-recovery-form]'));
  const status = document.querySelector('[data-recovery-status]');
  const expiry = document.querySelector('[data-otp-expires]');
  const resend = document.querySelector('[data-resend-at]');
  let pending = false;
  const seconds = value => Math.max(0, Math.ceil((Date.parse(value) - Date.now()) / 1000));
  function updateTimers() {
    if (expiry) {
      const left = seconds(expiry.dataset.otpExpires);
      document.querySelector('[data-otp-countdown]').textContent = Math.floor(left / 60) + ':' + String(left % 60).padStart(2, '0');
    }
    if (resend) {
      const left = seconds(resend.dataset.resendAt);
      document.querySelector('[data-resend-countdown]').textContent = String(left) + 's';
      resend.disabled = pending || left > 0;
    }
  }
  function notice(message, success = false) {
    if (!status) return;
    status.classList.remove('d-none', 'alert-danger', 'alert-success');
    status.classList.add(success ? 'alert-success' : 'alert-danger');
    status.textContent = message;
  }
  forms.forEach(form => {
    form.addEventListener('submit', async event => {
      event.preventDefault();
      if (pending || !form.reportValidity()) return;
      pending = true;
      const button = form.querySelector('[data-recovery-submit]');
      const label = button.textContent;
      button.textContent = form.dataset.loading || label;
      document.querySelectorAll('[data-recovery-submit]').forEach(control => control.disabled = true);
      try {
        const fields = Object.fromEntries(new FormData(form).entries());
        const csrf = fields.csrfmiddlewaretoken;
        delete fields.csrfmiddlewaretoken;
        const result = await fetch(form.action, {method:'POST', credentials:'same-origin', headers:{'Content-Type':'application/json', 'X-CSRFToken':csrf}, body:JSON.stringify(fields)});
        const data = await result.json();
        if (!result.ok) {
          const errors = data.errors ? Object.values(data.errors).flat().join(' ') : '';
          notice(errors || data.error || ui('Unable to complete the request. Please try again.'));
          if (data.retry_after && resend) resend.dataset.resendAt = new Date(Date.now() + data.retry_after * 1000).toISOString();
          if (data.next_url === '/forgot-password') window.location.replace(data.next_url);
          return;
        }
        if (data.next_url && ['/verify-otp','/reset-password','/login/'].includes(data.next_url)) {
          form.reset();
          window.location.assign(data.next_url);
          return;
        }
        if (data.expires_at && expiry) expiry.dataset.otpExpires = data.expires_at;
        if (data.resend_at && resend) resend.dataset.resendAt = data.resend_at;
        if (data.message) notice(data.message, true);
        const code = document.querySelector('[name="otp"]');
        if (code) { code.value = ''; code.focus(); }
      } catch (_) {
        notice(ui('Unable to complete the request. Please try again.'));
      } finally {
        pending = false;
        button.textContent = label;
        document.querySelectorAll('[data-recovery-submit]').forEach(control => control.disabled = false);
        updateTimers();
      }
    });
  });
  document.querySelector('[data-toggle-recovery-password]')?.addEventListener('click', function () {
    const shown = this.getAttribute('aria-pressed') !== 'true';
    document.querySelectorAll('[name="new_password1"], [name="new_password2"]').forEach(input => input.type = shown ? 'text' : 'password');
    this.setAttribute('aria-pressed', String(shown));
    this.textContent = ui(shown ? 'Hide passwords' : 'Show passwords');
  });
  updateTimers();
  if (expiry || resend) window.setInterval(updateTimers, 1000);
  window.addEventListener('pageshow', event => { if (event.persisted) window.location.reload(); });
})();
