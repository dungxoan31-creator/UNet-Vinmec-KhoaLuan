import assert from 'node:assert/strict';
import test from 'node:test';
import { adminSections, renderAdminNavigation } from '../frontend/app/admin-navigation.js';
import { icon } from '../frontend/app/ui.js';

test('every admin destination has a unique icon, distinct from overview and preferences', () => {
  const paths = [...renderAdminNavigation(null).matchAll(/<path d="([^"]+)"/g)].map(match => match[1]);
  assert.equal(paths.length, 6);
  const reserved = [icon('grid'), icon('settings')].map(svg => svg.match(/<path d="([^"]+)"/)[1]);
  assert.equal(new Set([...paths, ...reserved]).size, 8, 'navigation icons must not repeat');
});

test('sidebar has one link per existing admin destination and one current page', () => {
  const html = renderAdminNavigation('departments');
  const links = [...html.matchAll(/<a href="#admin\/([^"]+)" title="([^"]+)"[^>]*>.*?<span>([^<]+)<\/span><\/a>/g)];
  assert.deepEqual(links.map(([, key]) => key), [
    'reports', 'users', 'facilities', 'departments', 'cases', 'audit',
  ]);
  for (const [, key, title, label] of links) {
    assert.equal(title, adminSections[key], key);
    assert.equal(label, title, key);
  }
  assert.equal((html.match(/aria-current="page"/g) || []).length, 1);
  assert.match(html, /href="#admin\/departments"[^>]*aria-current="page"/);
  assert.doesNotMatch(html, /<details|<summary|nav-group/);
  assert.match(html, /Thông tin ca/);
  assert.match(html, /Nhật ký hoạt động/);
  assert.doesNotMatch(html, /href="#admin\/models"|Mô hình AI/);
});

test('default and invalid administration sections select reports; other pages select none', () => {
  for (const section of [undefined, '', 'unknown']) {
    assert.match(renderAdminNavigation(section), /href="#admin\/reports"[^>]*aria-current="page"/);
  }
  assert.doesNotMatch(renderAdminNavigation(null), /aria-current/);
});

test('every sidebar destination can be selected directly', () => {
  for (const section of Object.keys(adminSections).filter(key => key !== 'models')) {
    assert.match(renderAdminNavigation(section), new RegExp(`href="#admin/${section}"[^>]*aria-current="page"`));
  }
});
