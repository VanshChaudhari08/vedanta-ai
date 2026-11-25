/* Export the complete saved diagnosis and the signed video snapshot currently shown. */
(function () {
  const ui = (text) => window.VedantaI18n?.t(text) || text;
  let printFrame;
  document.addEventListener('click', function (event) {
    const action = event.target.closest('[data-diagnostic-export]');
    if (!action) return;
    const node = document.getElementById('reportExportUrl');
    const url = node && JSON.parse(node.textContent);
    if (!url) { window.alert(ui('The saved report is unavailable. Open the scan from Scan History.')); return; }
    const section = document.querySelector('[data-inline-recommendations="true"]');
    const status = section?.querySelector('[data-youtube-status]');
    if (document.querySelector('#resultContent [data-guidance-pending]') || status?.querySelector('.spinner-border') || (section?.dataset.exportLoading === 'true' && !section.dataset.exportToken)) {
      window.alert(ui('Report information is still loading. Please wait before exporting.')); return;
    }
    const form = document.createElement('form');
    form.method = 'POST'; form.action = url; form.target = '_blank';
    if (action.dataset.diagnosticExport === 'print') {
      printFrame?.remove();
      const frame = document.createElement('iframe');
      frame.name = 'vedanta-report-print-frame';
      frame.title = ui('Print report');
      frame.setAttribute('aria-hidden', 'true');
      frame.tabIndex = -1;
      // Keep the frame renderable for printing without opening a page or tab.
      Object.assign(frame.style, {position:'fixed',width:'1px',height:'1px',left:'-10000px',top:'0',border:'0'});
      const failed = () => {
        frame.remove();
        if (printFrame === frame) printFrame = null;
        window.alert(ui('The report could not be prepared. Please try again.'));
      };
      frame.onload = () => {
        const report = frame.contentDocument;
        if (!report) { failed(); return; }
        if (!report.body?.textContent.trim()) return; // Initial about:blank.
        if (!report.querySelector('.report-document')) {
          failed(); return;
        }
        frame.contentWindow.addEventListener('afterprint', () => {
          frame.remove();
          if (printFrame === frame) printFrame = null;
        }, {once:true});
      };
      frame.onerror = failed;
      document.body.append(frame);
      printFrame = frame;
      form.target = frame.name;
    }
    const fields = {csrfmiddlewaretoken:document.querySelector('#guidanceToken input')?.value || '', format:action.dataset.diagnosticExport, video_token:section?.dataset.exportToken || ''};
    for (const [name,value] of Object.entries(fields)) {
      const input = document.createElement('input'); input.type = 'hidden'; input.name = name; input.value = value; form.append(input);
    }
    document.body.append(form); form.submit(); form.remove();
  });
})();
