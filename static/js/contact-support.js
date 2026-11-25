(() => {
  'use strict';
  const dialog = document.querySelector('[data-contact-dialog]');
  if (!dialog) return;
  const address = document.getElementById('contactDialogAddress');
  const subject = dialog.querySelector('[data-contact-subject]');
  const gmail = dialog.querySelector('[data-contact-gmail]');
  const outlook = dialog.querySelector('[data-contact-outlook]');

  document.querySelectorAll('[data-contact-email]').forEach(link => {
    link.addEventListener('click', event => {
      if (typeof dialog.showModal !== 'function') return;
      event.preventDefault();
      const url = new URL(link.href);
      const recipient = decodeURIComponent(url.pathname);
      const topic = url.searchParams.get('subject') || 'Vedanta.ai support';
      address.value = recipient;
      subject.textContent = topic;
      const outlookCompose = new URL('https://outlook.live.com/mail/0/deeplink/compose');
      outlookCompose.search = new URLSearchParams({to: recipient, subject: topic}).toString();
      outlook.href = outlookCompose.href;
      const compose = new URL('https://mail.google.com/mail/');
      compose.search = new URLSearchParams({view: 'cm', fs: '1', to: recipient, su: topic}).toString();
      gmail.href = compose.href;
      dialog.querySelectorAll('[data-contact-copy-status]').forEach(status => { status.textContent = ''; });
      dialog.showModal();
    });
  });

  document.querySelectorAll('[data-contact-copy]').forEach(button => {
    button.addEventListener('click', async () => {
      const field = document.getElementById(button.dataset.copyTarget);
      const status = button.parentElement.querySelector('[data-contact-copy-status]')
        || button.parentElement.parentElement.querySelector('[data-contact-copy-status]');
      try {
        if (!navigator.clipboard?.writeText) throw new Error('Clipboard unavailable');
        await navigator.clipboard.writeText(field.value);
        status.textContent = dialog.dataset.copiedMessage;
      } catch (_) {
        field.focus();
        field.select();
        field.setSelectionRange(0, field.value.length);
        status.textContent = dialog.dataset.copyFailedMessage;
      }
    });
  });
})();
