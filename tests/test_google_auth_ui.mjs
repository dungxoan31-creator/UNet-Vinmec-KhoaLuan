import assert from 'node:assert/strict';
import test from 'node:test';
import * as auth from '../frontend/app/auth.js';

test('unauthenticated screen offers Google sign-in without local credential flows', () => {
  globalThis.location = { hash: '#login' };
  const html = auth.renderAuth('login');

  assert.match(html, /googleSignInMount/);
  assert.doesNotMatch(html, /name=["'](?:username|password|email)["']/i);
  assert.doesNotMatch(html, /đăng ký|quên mật khẩu|microsoft|with microsoft/i);
});

test('Google Identity Services owns the rendered button and posts to the configured backend', () => {
  assert.equal(typeof auth.googleSignInMarkup, 'function');
  const html = auth.googleSignInMarkup({
    enabled: true,
    client_id: 'vinmec.apps.googleusercontent.com',
    callback_uri: 'https://clinic.example.test/api/auth/google/callback',
  });

  assert.equal((html.match(/g_id_signin/g) || []).length, 1);
  assert.match(html, /g_id_onload/);
  assert.match(html, /data-client_id="vinmec\.apps\.googleusercontent\.com"/);
  assert.ok(html.includes('data-login_uri="https://clinic.example.test/api/auth/google/callback"'));
  assert.match(html, /data-text="signin_with"/);
  assert.doesNotMatch(html, /<button/);
});

test('unauthenticated screen renders interactive contact help button', () => {
  globalThis.location = { hash: '#login' };
  const html = auth.renderAuth('login');

  assert.match(html, /id="authHelpBtn"/);
  assert.match(html, /Không thể đăng nhập\?/);
  assert.match(html, /Liên hệ quản trị viên hệ thống\./);
});

test('openAuthSupportModal populates contact info with phone and email', () => {
  const mockModal = {
    innerHTML: '',
    querySelectorAll: () => [],
    showModal: () => {},
  };
  globalThis.document = {
    querySelector: (s) => (s === '#modal' ? mockModal : null),
  };

  auth.openAuthSupportModal();
  assert.ok(mockModal.innerHTML.includes('0856 532 915'));
  assert.ok(mockModal.innerHTML.includes('dungxoan31@gmail.com'));
  assert.ok(mockModal.innerHTML.includes('Liên hệ Quản trị viên Hệ thống'));
});

test('bindAuthHelp registers click handler on authHelpBtn', () => {
  let clickHandler = null;
  const mockBtn = {
    set onclick(fn) {
      clickHandler = fn;
    },
    get onclick() {
      return clickHandler;
    },
  };
  globalThis.document = {
    querySelector: (s) => (s === '#authHelpBtn' ? mockBtn : null),
  };

  auth.bindAuthHelp();
  assert.equal(typeof clickHandler, 'function');
});
