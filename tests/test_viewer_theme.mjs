import assert from 'node:assert/strict';
import test from 'node:test';

globalThis.document ??= { documentElement: { dataset: {} } };
const { applyTheme } = await import('../frontend/app/navigation.js');
const { state } = await import('../frontend/app/state.js');

test('viewer is always dark; other routes follow the saved preference', () => {
  for (const [pref, route, expected] of [
    ['light', 'viewer', 'dark'], ['system', 'viewer', 'dark'], ['dark', 'viewer', 'dark'],
    ['light', 'cases', 'light'], ['system', 'cases', 'light'], ['dark', 'cases', 'dark'],
  ]) {
    state.preferences.theme = pref;
    applyTheme(route);
    assert.equal(document.documentElement.dataset.theme, expected, `${pref} on ${route}`);
  }
});
