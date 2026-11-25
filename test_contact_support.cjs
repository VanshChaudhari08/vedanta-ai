const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const source = fs.readFileSync('static/js/contact-support.js', 'utf8');

function setup({clipboard = 'ok', modal = true} = {}) {
  const field = value => ({value, focus() {this.focused = true;}, select() {this.selected = true;}, setSelectionRange(start, end) {this.selection = [start, end];}});
  const main = field('help+plants@example.com'), address = field(''), subject = {}, gmail = {}, outlook = {};
  const status = {}, modalStatus = {}, writes = [];
  const dialog = {dataset: {copiedMessage: 'Copied successfully', copyFailedMessage: 'Select and copy manually'},
    querySelector: selector => ({'[data-contact-subject]': subject, '[data-contact-gmail]': gmail, '[data-contact-outlook]': outlook})[selector],
    querySelectorAll: () => [modalStatus]};
  if (modal) dialog.showModal = () => { dialog.opened = (dialog.opened || 0) + 1; };
  const link = topic => ({href: `mailto:help%2Bplants@example.com?subject=${encodeURIComponent(topic)}`, addEventListener(name, callback) {this.click = callback;}});
  const links = ['Detection support', 'History and report support', 'Disease information enquiry'].map(link);
  const button = (target, parent) => ({dataset: {copyTarget: target}, parentElement: parent, addEventListener(name, callback) {this.click = callback;}});
  const mainCopy = button('contactSupportAddress', {querySelector: () => status});
  const modalCopy = button('contactDialogAddress', {querySelector: () => null, parentElement: {querySelector: () => modalStatus}});
  const document = {querySelector: () => dialog,
    getElementById: id => id === 'contactDialogAddress' ? address : main,
    querySelectorAll: selector => selector === '[data-contact-email]' ? links : [mainCopy, modalCopy]};
  const navigator = clipboard === 'unavailable' ? {} : {clipboard: {writeText: async text => {if (clipboard === 'denied') throw Error('Denied'); writes.push(text);}}};
  vm.runInNewContext(source, {document, navigator, URL, URLSearchParams});
  return {links, address, main, subject, gmail, outlook, status, modalStatus, dialog, writes, mainCopy, modalCopy,
    open(index = 0) {let prevented = false; links[index].click({preventDefault() {prevented = true;}}); return prevented;}};
}

test('all support buttons open an in-page dialog without invoking the mail app', () => {
  const state = setup();
  for (let index = 0; index < 3; index++) {
    assert.equal(state.open(index), true);
    assert.equal(state.address.value, 'help+plants@example.com');
    const compose = new URL(state.outlook.href);
    assert.equal(compose.origin, 'https://outlook.live.com');
    assert.equal(compose.searchParams.get('to'), 'help+plants@example.com');
    assert.equal(compose.searchParams.get('subject'), state.subject.textContent);
  }
  assert.equal(state.dialog.opened, 3);
});
test('Gmail receives the configured address and the selected category subject', () => {
  const state = setup(); state.open(2);
  const url = new URL(state.gmail.href);
  assert.equal(url.origin, 'https://mail.google.com');
  assert.equal(url.searchParams.get('to'), 'help+plants@example.com');
  assert.equal(url.searchParams.get('su'), 'Disease information enquiry');
  assert.equal(state.subject.textContent, 'Disease information enquiry');
});
test('copy works from both the visible address and the dialog', async () => {
  const state = setup(); await state.mainCopy.click();
  assert.equal(state.status.textContent, 'Copied successfully');
  state.open(); await state.modalCopy.click();
  assert.equal(state.modalStatus.textContent, 'Copied successfully');
  assert.deepEqual(state.writes, ['help+plants@example.com', 'help+plants@example.com']);
});
test('clipboard denial selects the address and shows an honest manual-copy fallback', async () => {
  for (const clipboard of ['denied', 'unavailable']) {
    const state = setup({clipboard}); state.open(); await state.modalCopy.click();
    assert.ok(state.address.focused && state.address.selected);
    assert.equal(state.modalStatus.textContent, 'Select and copy manually');
    assert.equal(state.writes.length, 0);
  }
});
test('unsupported dialog browsers retain the native email link fallback', () => {
  const state = setup({modal: false});
  assert.equal(state.open(), false);
  assert.equal(state.dialog.opened, undefined);
});
